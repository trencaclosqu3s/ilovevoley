/** @type {import('tailwindcss').Config} */
module.exports = {
  darkMode: 'class',
  content: [
    './ilovevoley/**/*.html',
    './ilovevoley/**/*.py',
    './ilovevoley/static/js/**/*.js',
  ],
  theme: {
    extend: {
      colors: {
        'csj-purple': 'rgb(var(--brand-rgb, 155 127 191) / <alpha-value>)',
        'csj-yellow': '#F4D47C',
        // Relleno sólido derivado del PRIMARIO (oscurecido); el secundario del tenant es --accent (detalles).
        'csj-purple-dark': 'var(--brand-solid, rgb(var(--brand-dark-rgb, 123 95 160)))',
        accent: 'var(--accent, rgb(var(--brand-dark-rgb, 123 95 160)))',
        'csj-yellow-dark': '#E5C05A',
        'brand-gradient-from': 'rgb(var(--brand-gradient-from-rgb, 1 105 111) / <alpha-value>)',
        'brand-gradient-to': 'rgb(var(--brand-gradient-to-rgb, 0 77 82) / <alpha-value>)',
        // Tokens del rediseño: derivados en includes/theme_tokens.html a partir de --brand / --brand-dark.
        surface: 'var(--surface)',
        line: 'var(--line)',
        tint: 'var(--tint)',
        'brand-text': 'var(--brand-text)',
        ink: 'var(--ink)',
        muted: 'var(--muted)',
        page: 'var(--bg)',
      },
      fontFamily: {
        display: ['"Bricolage Grotesque"', 'system-ui', 'sans-serif'],
        sans: ['"DM Sans"', 'system-ui', 'sans-serif'],
      },
    },
  },
  plugins: [
    // `nav:` = la barra de escritorio cabe entera: desde lg, o desde xl si la cuenta
    // ve más iconos (`nav-wide` en <html>). Navbar, barra inferior y avisos flotantes
    // deben cambiar a la vez.
    ({ addVariant }) => addVariant('nav', [
      '@media (min-width: 1024px) { :root:not(.nav-wide) & }',
      '@media (min-width: 1280px) { :root.nav-wide & }',
    ]),
  ],
}
