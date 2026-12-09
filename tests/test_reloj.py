import unittest
from unittest.mock import Mock

from infra.probar_reloj import aplicar_correccion


class CorreccionRelojTests(unittest.TestCase):
    def setUp(self):
        self.restaurar = Mock()
        self.fallo_tls = {"curl": 60, "error": "SSL certificate problem: certificate is not yet valid"}

    def test_accion_del_modelo_ejecuta_la_restauracion_autorizada(self):
        aplicada = aplicar_correccion(
            {"accion": "restaurar_hora_laboratorio"},
            self.fallo_tls, 100, 200, self.restaurar,
        )
        self.assertTrue(aplicada)
        self.restaurar.assert_called_once()

    def test_si_modelo_pide_revision_no_ejecuta_la_accion(self):
        aplicada = aplicar_correccion(
            {"accion": "revision_manual"}, self.fallo_tls, 100, 200, self.restaurar,
        )
        self.assertFalse(aplicada)
        self.restaurar.assert_not_called()

    def test_error_de_red_sin_desfase_no_autoriza_un_cambio_de_hora(self):
        aplicada = aplicar_correccion(
            {"accion": "restaurar_hora_laboratorio"},
            {"curl": 6, "error": "Could not resolve host"}, 200, 200, self.restaurar,
        )
        self.assertFalse(aplicada)
        self.restaurar.assert_not_called()
