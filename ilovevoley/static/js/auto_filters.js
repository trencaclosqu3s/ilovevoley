/**
 * Sistema genérico de filtros automáticos
 * Aplica filtros sin necesidad de pulsar botón "Aplicar"
 * 
 * Uso:
 * 1. Agregar la clase 'auto-filter' a cualquier select, input o checkbox
 * 2. El script detectará cambios automáticamente y recargará la página con los filtros aplicados
 * 
 * Ejemplo:
 * <select name="category" class="auto-filter">
 *   <option value="">Todas</option>
 *   <option value="1">Categoría 1</option>
 * </select>
 */

document.addEventListener('DOMContentLoaded', function() {
    // Seleccionar todos los elementos con la clase 'auto-filter'
    const autoFilterElements = document.querySelectorAll('.auto-filter');
    
    autoFilterElements.forEach(function(element) {
        // 'change' en todos: en un texto salta al pulsar Intro o salir del campo, no
        // a cada letra; recargar mientras se escribe en el móvil cerraba el teclado.
        element.addEventListener('change', function() {
            applyFilters(element);
        });
    });
});

/**
 * Aplica los filtros recargando la página con los parámetros actualizados
 */
function applyFilters(changedElement) {
    // Mostrar indicador de carga
    showLoadingIndicator(changedElement);
    
    // Obtener la URL actual
    const url = new URL(window.location);
    
    // Limpiar parámetro de página al cambiar filtros
    url.searchParams.delete('page');
    
    // Actualizar o agregar el parámetro del filtro cambiado
    const filterName = changedElement.name;
    let filterValue;
    
    // Manejar checkboxes de forma especial
    if (changedElement.type === 'checkbox') {
        if (changedElement.checked) {
            filterValue = changedElement.value;
        } else {
            filterValue = changedElement.dataset.uncheckedValue !== undefined ? changedElement.dataset.uncheckedValue : '';
        }
    } else {
        filterValue = changedElement.value;
    }
    
    if (filterValue === '' || filterValue === null) {
        if (filterName === 'season') {
            url.searchParams.set('season', '');
        } else {
            // Si el valor está vacío, eliminar el parámetro
            url.searchParams.delete(filterName);
        }
    } else {
        // Actualizar el parámetro
        url.searchParams.set(filterName, filterValue);
    }
    
    // Recargar la página con los nuevos parámetros
    window.location.href = url.toString();
}

/**
 * Muestra un indicador visual de que el filtro se está aplicando
 */
function showLoadingIndicator(element) {
    // Agregar clase de loading al elemento
    element.classList.add('opacity-50', 'pointer-events-none');
    
    // Agregar spinner si no existe
    const existingSpinner = document.getElementById('filter-loading-spinner');
    if (existingSpinner) return;
    
    const spinner = document.createElement('div');
    spinner.id = 'filter-loading-spinner';
    spinner.className = 'fixed top-4 right-4 z-50 bg-surface border border-line text-ink rounded-2xl shadow-lg shadow-black/5 p-4 flex items-center gap-3';
    spinner.setAttribute('role', 'status');
    const ring = document.createElement('div');
    ring.className = 'animate-spin rounded-full h-5 w-5 border-2 border-line border-t-brand-text';
    ring.setAttribute('aria-hidden', 'true');
    const label = document.createElement('span');
    label.className = 'text-sm font-medium';
    // El texto llega traducido desde base.html (data-filter-loading en <body>).
    label.textContent = document.body.dataset.filterLoading || 'Aplicando filtro…';
    spinner.append(ring, label);
    
    document.body.appendChild(spinner);
}

/**
 * Función auxiliar para obtener todos los filtros activos
 * Útil si necesitas hacer peticiones AJAX en lugar de recargar la página
 */
function getCurrentFilters() {
    const filters = {};
    const autoFilterElements = document.querySelectorAll('.auto-filter');
    
    autoFilterElements.forEach(function(element) {
        const name = element.name;
        const value = element.value;
        
        if (value !== '' && value !== null) {
            filters[name] = value;
        }
    });
    
    return filters;
}

