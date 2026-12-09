import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from infra.remediacion.servicio import Remediador

ALERTA = {
    "tipo": "nginx_demo_http",
    "estado": "firing",
    "huella": "alerta-laboratorio",
    "inicio": "2026-12-09 09:09:59.417000",
}


class RemediadorTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.remediador = Remediador(Path(directory.name) / "pruebas.sqlite")
        self.remediador.nginx_activo = Mock(return_value=False)
        self.remediador.http_operativo = Mock(side_effect=[False, True])
        self.remediador.consultar_modelo = Mock(
            return_value=("Servicio detenido", "reiniciar_nginx_demo", 0.1)
        )
        self.remediador.iniciar_nginx = Mock()

    def test_arranca_servicio_y_verifica_http(self):
        resultado = self.remediador.procesar(ALERTA)
        self.assertEqual(resultado["resultado"], "recuperado")
        self.remediador.iniciar_nginx.assert_called_once()

    def test_un_evento_repetido_no_reintenta_si_persiste_el_fallo(self):
        self.remediador.http_operativo = Mock(return_value=False)
        with patch("infra.remediacion.servicio.time.sleep"):
            primero = self.remediador.procesar(ALERTA)
            segundo = self.remediador.procesar(ALERTA)
        self.assertEqual(primero["resultado"], "fallo_persistente")
        self.assertEqual(segundo["resultado"], "duplicado")
        self.remediador.iniciar_nginx.assert_called_once()

    def test_recomendacion_de_reiniciar_para_disco_va_a_revision(self):
        resultado = self.remediador.procesar(dict(ALERTA, tipo="disco_alto"))
        self.assertEqual(resultado["resultado"], "revision_manual")
        self.remediador.iniciar_nginx.assert_not_called()

    def test_sin_ollama_envia_a_revision(self):
        self.remediador.consultar_modelo.side_effect = TimeoutError()
        self.assertEqual(self.remediador.procesar(ALERTA)["resultado"], "revision_manual")
        self.remediador.iniciar_nginx.assert_not_called()

    def test_descarta_evento_resuelto(self):
        self.assertEqual(
            self.remediador.procesar(dict(ALERTA, estado="resolved"))["resultado"],
            "cerrado",
        )
        self.remediador.iniciar_nginx.assert_not_called()

    def test_rechaza_alerta_sin_identificador_de_episodio(self):
        with self.assertRaises(ValueError):
            self.remediador.procesar(dict(ALERTA, inicio=""))
        self.remediador.iniciar_nginx.assert_not_called()

    def test_sonda_tolera_reinicio_de_conexion_durante_arranque(self):
        with patch("infra.remediacion.servicio.urlopen", side_effect=ConnectionResetError):
            self.assertFalse(Remediador.http_operativo(self.remediador))

    def test_api_503_con_salud_200_se_deriva_a_revision(self):
        self.remediador.estado_http = Mock(side_effect=[200, 503, 503])
        self.remediador.upstreams = Mock(return_value=("http://api-dependencia:80/estado", "http://api-dependencia:80/estado"))
        resultado = self.remediador.procesar(dict(ALERTA, tipo="api_dependencia"))
        self.assertEqual(resultado["resultado"], "revision_manual")
        self.assertEqual(resultado["evidencia"]["api_salud_http"], 200)
        self.assertEqual(resultado["evidencia"]["api_datos_http"], 503)
        self.remediador.iniciar_nginx.assert_not_called()

    def test_api_503_con_dependencia_sana_y_ruta_incorrecta_detecta_deriva(self):
        self.remediador.estado_http = Mock(side_effect=[200, 503, 200])
        self.remediador.upstreams = Mock(
            return_value=(
                "http://api-dependencia:80/estado",
                "http://api-dependencia:80/estado-inexistente",
            )
        )
        resultado = self.remediador.procesar(dict(ALERTA, tipo="api_dependencia"))
        self.assertEqual(resultado["resultado"], "revision_manual")
        self.assertEqual(resultado["evidencia"]["dependencia_http"], 200)
        self.assertTrue(resultado["evidencia"]["configuracion_cambiada"])
        self.remediador.iniciar_nginx.assert_not_called()

    def test_api_restaurada_si_modelo_autoriza_volver_a_referencia(self):
        self.remediador.estado_http = Mock(side_effect=[200, 503, 200, 200])
        self.remediador.upstreams = Mock(return_value=(
            "http://api-dependencia:80/estado",
            "http://api-dependencia:80/estado-inexistente",
        ))
        self.remediador.consultar_modelo.return_value = (
            "La ruta del proxy ha cambiado", "restaurar_proxy_api", 0.1
        )
        self.remediador.restaurar_proxy_api = Mock()
        resultado = self.remediador.procesar(dict(ALERTA, tipo="api_dependencia"))
        self.assertEqual(resultado["resultado"], "recuperado")
        self.assertEqual(resultado["verificacion"], "HTTP 200")
        self.remediador.restaurar_proxy_api.assert_called_once()
        self.remediador.iniciar_nginx.assert_not_called()

    def test_api_sin_dependencia_sana_no_restaura_la_configuracion(self):
        self.remediador.estado_http = Mock(side_effect=[200, 503, 503])
        self.remediador.upstreams = Mock(return_value=(
            "http://api-dependencia:80/estado",
            "http://api-dependencia:80/estado-inexistente",
        ))
        self.remediador.consultar_modelo.return_value = (
            "Propuesta no compatible con la evidencia", "restaurar_proxy_api", 0.1
        )
        self.remediador.restaurar_proxy_api = Mock()
        self.assertEqual(
            self.remediador.procesar(dict(ALERTA, tipo="api_dependencia"))["resultado"],
            "revision_manual",
        )
        self.remediador.restaurar_proxy_api.assert_not_called()

    def test_api_401_pide_intervencion_sin_tocar_credenciales(self):
        self.remediador.estado_http = Mock(side_effect=[200, 401, 200])
        self.remediador.upstreams = Mock(return_value=(
            "http://api-dependencia:80/estado",
            "http://api-dependencia:80/estado",
        ))
        self.remediador.consultar_modelo.return_value = (
            "La dependencia rechaza la credencial", "revision_manual", 0.1
        )
        self.remediador.restaurar_proxy_api = Mock()
        resultado = self.remediador.procesar(dict(ALERTA, tipo="api_dependencia"))
        self.assertEqual(resultado["resultado"], "revision_manual")
        self.assertEqual(resultado["motivo"], "credencial_rechazada")
        self.assertIn("credencial", resultado["siguiente_paso"])
        self.assertEqual(resultado["evidencia"]["api_datos_http"], 401)
        self.remediador.restaurar_proxy_api.assert_not_called()
        self.remediador.iniciar_nginx.assert_not_called()
