import io
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from ilovevoley.videos.utils import check_image_with_vision_api


@override_settings(GOOGLE_VISION_ENABLED=True)
class VisionApiFailureTests(SimpleTestCase):
    def test_un_fallo_de_vision_manda_la_imagen_a_moderacion_manual(self):
        """Si Vision falla, la imagen queda como no segura (moderación manual) en vez de romper la subida."""
        with patch('google.cloud.vision.ImageAnnotatorClient', side_effect=RuntimeError('cuota agotada')):  # frontera
            result = check_image_with_vision_api(io.BytesIO(b'x'))
        self.assertFalse(result['safe'])
        self.assertEqual(result['details']['error'], 'cuota agotada')
