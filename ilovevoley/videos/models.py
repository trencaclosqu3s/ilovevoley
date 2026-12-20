"""Solo para migraciones históricas: 0012 y 0015 (``image_upload_path``), 0019
(``player_``/``staff_photo_upload_path``) y 0020 (``person_photo_upload_path``)
citan estas funciones por su ruta en este módulo. No borrar ninguna.
"""

from ilovevoley.content.models import image_upload_path  # noqa: F401
from ilovevoley.rosters.models import person_photo_upload_path  # noqa: F401
from ilovevoley.rosters.models.legacy import player_photo_upload_path, staff_photo_upload_path  # noqa: F401
