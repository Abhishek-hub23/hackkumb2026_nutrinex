/** @type {import('tailwindcss').Config} */
// San Francisco. Apple exposes it to web pages only through these system names;
// its licence does not allow bundling the font file.
const sf = ['-apple-system', 'BlinkMacSystemFont', '"SF Pro Text"', '"SF Pro Display"', 'system-ui', '"Segoe UI"', 'Roboto', '"Noto Sans"', 'sans-serif'];
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: { sans: sf, mono: ['ui-monospace', '"SF Mono"', 'Menlo', 'Consolas', 'monospace'] },
      colors: {
        ink: "#1D1D1F", soft: "#5F6065", line: "#E6E6EA", canvas: "#F7F7F9",
        accent: "rgb(var(--accent) / <alpha-value>)",
        good: "#2E7D32", warn: "#8F5500", warnbg: "#FFF6E9", bad: "#C62828",
      },
      borderRadius: { card: "16px" },
    },
  },
  plugins: [],
};
