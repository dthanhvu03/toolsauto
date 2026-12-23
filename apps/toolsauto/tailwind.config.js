/** Tailwind cho giao diện HTMX của toolsauto (templates + class viết trong .py).
 *  Build bằng tailwind đã cài ở apps/admin:  cd apps/admin && npm run build:css  (PLAN-263). */
/** @type {import('tailwindcss').Config} */
module.exports = {
  content: {
    relative: true,
    files: ["./templates/**/*.html", "./templates/**/*.js", "./**/*.py"],
  },
  theme: {
    extend: {},
  },
  plugins: [],
}
