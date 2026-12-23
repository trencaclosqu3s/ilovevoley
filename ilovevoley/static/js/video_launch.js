// Sustituye la portada de content/_video_launch.html por el reproductor al pulsarla.
document.addEventListener('click', function (event) {
    const button = event.target.closest('.video-launch');
    if (!button) return;
    const embedUrl = button.dataset.embed;
    const iframe = document.createElement('iframe');
    iframe.title = button.dataset.title;
    iframe.className = 'block w-full aspect-video';
    iframe.allow = 'accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share';
    iframe.allowFullscreen = true;
    // Django envía Referrer-Policy: same-origin y YouTube rechaza el embed sin referrer (error 153).
    iframe.referrerPolicy = 'strict-origin-when-cross-origin';
    iframe.src = embedUrl + (embedUrl.includes('?') ? '&' : '?') + 'autoplay=1';
    button.replaceWith(iframe);
    // El botón enfocado desaparece: sin esto, el foco de teclado vuelve al principio de la página.
    iframe.focus();
});
