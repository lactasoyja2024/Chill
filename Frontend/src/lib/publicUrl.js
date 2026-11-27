/** Resolve a file in /public against Vite's base path (e.g. "/Chill/" on GitHub Pages). */
export const publicUrl = (path) => `${import.meta.env.BASE_URL}${path.replace(/^\//, '')}`
