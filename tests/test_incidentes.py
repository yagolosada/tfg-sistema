import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from infra.remediacion.incidentes import ErrorKeep, IncidentesKeep
from infra.remediacion.servicio import Remediador


ALERTA = {
    "tipo": "nginx_demo_http",
    "estado": "firing",
    "huella": "nginx-lab",
    "inicio": "2026-12-09 11:00:00.000000",
}


class KeepDePrueba(IncidentesKeep):
    def __init__(self, base):
        super().__init__(base)
        self.llamadas = []
        self.incidentes = {}
        self.error_cierre = False

    def peticion(self, metodo, ruta, datos=None):
        self.llamadas.append((metodo, ruta, datos))
        if metodo == "POST" and ruta == "/incidents":
            nuevo = dict(datos, status="firing", alerts_count=0)
            self.incidentes[nuevo["id"]] = nuevo
            return nuevo.copy()
        partes = ruta.split("/")
        registro = self.incidentes.get(partes[2])
        if metodo == "GET":
            return None if registro is None else registro.copy()
        if ruta.endswith("/alerts"):
            registro["alerts_count"] = len(datos)
        if ruta.endswith("/status"):
            if self.error_cierre:
                raise ErrorKeep("Keep no disponible")
            registro["status"] = datos["status"]
        if metodo == "PUT":
            registro.update(datos)
        return registro.copy()


class CicloIncidenteTests(unittest.TestCase):
    def setUp(self):
        directorio = tempfile.TemporaryDirectory()
        self.addCleanup(directorio.cleanup)
        base = Path(directorio.name) / "estado.sqlite"
        self.keep = KeepDePrueba(base)
        self.remediador = Remediador(base, incidentes=self.keep)
        self.remediador.evaluar = Mock(
            return_value={
                "resultado": "recuperado",
                "accion_ejecutada": "reiniciar_nginx_demo",
                "verificacion": "HTTP 200",
            }
        )

    def test_crea_vincula_y_cierra_unicamente_tras_verificar_la_correccion(self):
        def evaluar(*_):
            self.assertEqual(len(self.keep.incidentes), 1)
            registro = next(iter(self.keep.incidentes.values()))
            self.assertEqual(registro["resolve_on"], "never")
            self.assertEqual(registro["status"], "firing")
            self.assertEqual(registro["alerts_count"], 1)
            return {
                "resultado": "recuperado",
                "accion_ejecutada": "reiniciar_nginx_demo",
                "verificacion": "HTTP 200",
            }

        self.remediador.evaluar.side_effect = evaluar
        resultado = self.remediador.procesar(ALERTA)
        self.assertEqual(resultado["estado_incidente"], "resolved")
        repetido = self.remediador.procesar(ALERTA)
        self.assertEqual(repetido["incidente_id"], resultado["incidente_id"])
        self.assertEqual(sum(ruta.endswith("/status") for _, ruta, _ in self.keep.llamadas), 1)
        self.remediador.evaluar.assert_called_once()

    def test_revision_queda_abierta_aunque_grafana_resuelva_la_alerta(self):
        self.remediador.evaluar.return_value = {
            "resultado": "revision_manual",
            "siguiente_paso": "Sincronizar la credencial.",
        }
        resultado = self.remediador.procesar(ALERTA)
        id_incidente = resultado["incidente_id"]
        self.remediador.procesar(dict(ALERTA, estado="resolved"))
        self.assertEqual(self.keep.incidentes[id_incidente]["status"], "firing")
        self.assertIn("Sincronizar la credencial", self.keep.incidentes[id_incidente]["user_summary"])
        self.assertFalse(any(ruta.endswith("/status") for _, ruta, _ in self.keep.llamadas))

    def test_un_nuevo_episodio_de_la_misma_alerta_tiene_otro_incidente(self):
        anterior = self.remediador.procesar(ALERTA)
        nuevo = self.remediador.procesar(dict(ALERTA, inicio="2026-12-09 11:02:00.000000"))
        self.assertNotEqual(anterior["incidente_id"], nuevo["incidente_id"])

    def test_reintenta_publicar_el_cierre_sin_repetir_la_correccion(self):
        self.keep.error_cierre = True
        with self.assertRaises(ErrorKeep):
            self.remediador.procesar(ALERTA)
        self.keep.error_cierre = False
        resultado = self.remediador.procesar(ALERTA)
        self.assertEqual(resultado["estado_incidente"], "resolved")
        self.assertEqual(len(self.keep.incidentes), 1)
        self.remediador.evaluar.assert_called_once()

    def test_fallo_persistente_no_cierra_aunque_haya_ejecutado_una_accion(self):
        self.remediador.evaluar.return_value = {
            "resultado": "fallo_persistente",
            "accion_ejecutada": "reiniciar_nginx_demo",
        }
        resultado = self.remediador.procesar(ALERTA)
        self.assertEqual(resultado["estado_incidente"], "firing")
        self.assertFalse(any(ruta.endswith("/status") for _, ruta, _ in self.keep.llamadas))
