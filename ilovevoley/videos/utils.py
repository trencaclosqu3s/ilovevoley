"""
Utilidades para el sistema de gestión de imágenes y videos
"""
import logging
from django.conf import settings

logger = logging.getLogger(__name__)


def check_image_with_vision_api(image_file, extract_labels=True, extract_text=True):
    """
    Verifica una imagen usando Google Vision API para detectar contenido inapropiado y extraer etiquetas

    Args:
        image_file: El archivo de imagen a verificar
        extract_labels: Si extraer etiquetas de la imagen
        extract_text: Si extraer texto de la imagen

    Returns:
        dict: Resultado de la verificación con los campos:
            - safe (bool): Si la imagen es segura
            - reasons (list): Lista de razones si no es segura
            - labels (list): Etiquetas detectadas
            - text (str): Texto detectado
            - details (dict): Detalles completos de la API
    """

    if not getattr(settings, 'GOOGLE_VISION_ENABLED', False):
        return {
            'safe': True,
            'reasons': [],
            'labels': [],
            'text': '',
            'details': {'message': 'Google Vision API no está habilitada'}
        }

    try:
        from google.cloud import vision

        # Inicializar cliente
        client = vision.ImageAnnotatorClient()

        # Leer imagen
        if hasattr(image_file, 'read'):
            content = image_file.read()
            image_file.seek(0)  # Reset file pointer
        else:
            with open(image_file.path, 'rb') as f:
                content = f.read()

        image = vision.Image(content=content)

        # Detectar contenido explícito/violento
        response = client.safe_search_detection(image=image)
        safe_search = response.safe_search_annotation

        # Definir niveles de seguridad
        likelihood_levels = {
            vision.Likelihood.UNKNOWN: 0,
            vision.Likelihood.VERY_UNLIKELY: 1,
            vision.Likelihood.UNLIKELY: 2,
            vision.Likelihood.POSSIBLE: 3,
            vision.Likelihood.LIKELY: 4,
            vision.Likelihood.VERY_LIKELY: 5
        }

        # Verificar diferentes tipos de contenido
        checks = {
            'adult': safe_search.adult,
            'violence': safe_search.violence,
            'racy': safe_search.racy,
            'medical': safe_search.medical,
            'spoof': safe_search.spoof
        }

        # Determinar si es segura (umbral: POSSIBLE o mayor es inseguro)
        unsafe_reasons = []
        for content_type, likelihood in checks.items():
            level = likelihood_levels.get(likelihood, 0)
            if level >= 3:  # POSSIBLE o mayor
                unsafe_reasons.append(f'{content_type}: {likelihood.name}')

        is_safe = len(unsafe_reasons) == 0

        # Inicializar variables para etiquetas y texto
        detected_labels = []
        detected_text = ""

        # Detectar etiquetas/objetos (opcional)
        if extract_labels:
            try:
                label_detection = client.label_detection(image=image)
                labels = label_detection.label_annotations

                # Extraer etiquetas relevantes para voleibol
                volleyball_related = ['volleyball', 'sport', 'game', 'team', 'player', 'ball', 'court', 'athletic',
                                      'competition']
                general_labels = ['celebration', 'victory', 'team', 'group', 'people', 'indoor', 'outdoor']

                for label in labels:
                    if label.score > 0.5:  # Solo etiquetas con alta confianza
                        label_text = label.description.lower()
                        # Incluir etiquetas relacionadas con voleibol o generales útiles
                        if (any(keyword in label_text for keyword in volleyball_related) or
                                any(keyword in label_text for keyword in general_labels) or
                                label.score > 0.8):  # O etiquetas con muy alta confianza
                            detected_labels.append(label_text)

                # Limitar a las 10 etiquetas más relevantes
                detected_labels = detected_labels[:10]

            except Exception:
                logger.exception("Error en detección de etiquetas")

        # Detectar texto (opcional)
        if extract_text:
            try:
                text_detection = client.text_detection(image=image)
                if text_detection.text_annotations:
                    detected_text = text_detection.text_annotations[0].description
                    # Limpiar y limitar texto detectado
                    detected_text = detected_text[:500] if detected_text else ""
            except Exception:
                logger.exception("Error en detección de texto")

        return {
            'safe': is_safe,
            'reasons': unsafe_reasons,
            'labels': detected_labels,
            'text': detected_text,
            'details': {
                'safe_search': {
                    'adult': safe_search.adult.name,
                    'violence': safe_search.violence.name,
                    'racy': safe_search.racy.name,
                    'medical': safe_search.medical.name,
                    'spoof': safe_search.spoof.name
                },
                'detected_text': detected_text,
                'detected_labels': detected_labels,
                'api_response_ok': True
            }
        }

    except Exception:
        # Log del error pero continuar
        logger.exception("Error en Google Vision API")

        return {
            'safe': False,  # Default a NO seguro si hay error - requiere moderación manual
            'reasons': ['Google Vision API error - requires manual review'],
            'labels': [],
            'text': '',
            'details': {
                'error': str(e),
                'api_response_ok': False
            }
        }


def process_vision_tags_for_volleyball(detected_labels, detected_text=''):
    """
    Procesa las etiquetas detectadas por Vision API para contexto de voleibol

    Args:
        detected_labels: Lista de etiquetas detectadas por Vision API
        detected_text: Texto detectado en la imagen

    Returns:
        list: Lista de etiquetas procesadas y relevantes para voleibol
    """
    # Mapeo de etiquetas en inglés a español
    label_mapping = {
        'volleyball': 'voleibol',
        'sport': 'deporte',
        'game': 'juego',
        'team': 'equipo',
        'player': 'jugador',
        'ball': 'balón',
        'court': 'cancha',
        'athletic': 'atlético',
        'competition': 'competición',
        'celebration': 'celebración',
        'victory': 'victoria',
        'group': 'grupo',
        'people': 'personas',
        'indoor': 'interior',
        'outdoor': 'exterior',
        'uniform': 'uniforme',
        'net': 'red',
        'spike': 'remate',
        'serve': 'saque',
        'jump': 'salto',
        'stadium': 'estadio',
        'gymnasium': 'gimnasio',
        'tournament': 'torneo',
        'match': 'partido',
        'win': 'victoria',
        'loss': 'derrota'
    }

    processed_tags = []

    # Procesar etiquetas detectadas
    for label in detected_labels:
        # Convertir a español si tiene mapeo
        spanish_label = label_mapping.get(label.lower(), label.lower())
        processed_tags.append(spanish_label)

    # Buscar palabras clave en texto detectado
    if detected_text:
        text_lower = detected_text.lower()
        volleyball_keywords = ['voleibol', 'volleyball', 'set', 'punto', 'partido', 'equipo', 'victoria', 'derrota']

        for keyword in volleyball_keywords:
            if keyword in text_lower and keyword not in processed_tags:
                processed_tags.append(keyword)

    # Eliminar duplicados manteniendo orden
    seen = set()
    unique_tags = []
    for tag in processed_tags:
        if tag not in seen:
            seen.add(tag)
            unique_tags.append(tag)

    return unique_tags[:8]  # Limitar a 8 etiquetas automáticas


def sanitize_image(image_file, max_size=2560, quality=85):
    """
    Sanea una imagen eliminando metadatos EXIF/GPS, normalizando la orientación
    y redimensionando si excede el tamaño máximo.

    Args:
        image_file: Django UploadedFile, File, BytesIO, o path
        max_size: Tamaño máximo de la imagen (por defecto 2560px)
        quality: Calidad JPEG (por defecto 85)

    Returns:
        InMemoryUploadedFile: Imagen saneada en memoria con identificador UUID y sin EXIF
    """
    try:
        from PIL import Image, ImageOps
        from io import BytesIO
        import uuid
        from django.core.files.uploadedfile import InMemoryUploadedFile

        try:
            from pillow_heif import register_heif_opener
            register_heif_opener()
        except ImportError:
            pass

        # Abrir imagen
        if hasattr(image_file, 'file'):
            img = Image.open(image_file.file)
        elif hasattr(image_file, 'read'):
            img = Image.open(image_file)
        else:
            img = Image.open(image_file)

        # Corregir orientación física según EXIF antes de purgar metadatos
        img = ImageOps.exif_transpose(img) or img

        # Redimensionar si supera límites razonables
        if max(img.size) > max_size:
            img.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)

        # Convertir a RGB (manejando transparencia con fondo blanco)
        if img.mode in ('RGBA', 'LA', 'P'):
            background = Image.new('RGB', img.size, (255, 255, 255))
            if img.mode in ('RGBA', 'LA'):
                background.paste(img, mask=img.split()[-1])
            else:
                rgba = img.convert('RGBA')
                background.paste(rgba, mask=rgba.split()[-1])
            img = background
        elif img.mode != 'RGB':
            img = img.convert('RGB')

        # Guardar como JPEG en memoria sin ningún parámetro de metadatos EXIF
        output = BytesIO()
        img.save(output, format='JPEG', quality=quality, optimize=True, progressive=True)
        output.seek(0)

        # Generar nombre UUID no predecible
        uuid_filename = f"{uuid.uuid4().hex}.jpg"
        field_name = getattr(image_file, 'field_name', None)

        return InMemoryUploadedFile(
            output,
            field_name=field_name,
            name=uuid_filename,
            content_type='image/jpeg',
            size=output.getbuffer().nbytes,
            charset=None,
        )

    except Exception as e:
        raise RuntimeError(f"Error saneando imagen: {str(e)}") from e


def build_uuid_upload_path(base_dir, filename):
    """
    Construye una ruta con prefijo base_dir y nombre de archivo UUID no predecible.
    Reutiliza el UUID si ya es válido, y normaliza extensiones HEIC/HEIF a .jpg.
    """
    import os
    import uuid

    name, ext = os.path.splitext(filename)
    ext = ext.lower()
    if not ext or ext in ['.heic', '.heif']:
        ext = '.jpg'
    try:
        uuid_hex = uuid.UUID(name).hex
    except (ValueError, AttributeError):
        uuid_hex = uuid.uuid4().hex
    return f"{base_dir.rstrip('/')}/{uuid_hex}{ext}"


def sanitize_model_image_field(instance, field_name, max_size=2560):
    """
    Sanea un campo de imagen de un modelo Django si se le ha asignado un nuevo archivo
    no guardado en almacenamiento (_committed=False).
    """
    field = getattr(instance, field_name, None)
    if field and not getattr(field, '_committed', True):
        sanitized = sanitize_image(field, max_size=max_size)
        setattr(instance, field_name, sanitized)
        return sanitized
    return None
