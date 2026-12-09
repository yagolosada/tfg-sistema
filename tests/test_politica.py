import unittest

from infra.remediacion.politica import autorizar_reinicio


class PoliticaDeReinicioTests(unittest.TestCase):
    def test_autoriza_caida_confirmada_del_servicio_de_prueba(self):
        self.assertTrue(
            autorizar_reinicio(
                "nginx_demo_http", "firing", "reiniciar_nginx_demo", False, False
            )
        )

    def test_rechaza_accion_ajena_a_la_incidencia(self):
        self.assertFalse(
            autorizar_reinicio(
                "disco_alto", "firing", "reiniciar_nginx_demo", False, False
            )
        )

    def test_rechaza_reinicio_si_http_ya_responde(self):
        self.assertFalse(
            autorizar_reinicio(
                "nginx_demo_http", "firing", "reiniciar_nginx_demo", True, False
            )
        )

    def test_rechaza_si_estado_del_servicio_no_se_pudo_comprobar(self):
        self.assertFalse(
            autorizar_reinicio(
                "nginx_demo_http", "firing", "reiniciar_nginx_demo", False, None
            )
        )

    def test_rechaza_si_el_servicio_esta_activo(self):
        self.assertFalse(
            autorizar_reinicio(
                "nginx_demo_http", "firing", "reiniciar_nginx_demo", False, True
            )
        )

    def test_rechaza_alerta_resuelta_o_modelo_no_disponible(self):
        for estado, accion in (
            ("resolved", "reiniciar_nginx_demo"),
            ("firing", None),
            ("firing", "revision_manual"),
        ):
            with self.subTest(estado=estado, accion=accion):
                self.assertFalse(
                    autorizar_reinicio("nginx_demo_http", estado, accion, False, False)
                )
