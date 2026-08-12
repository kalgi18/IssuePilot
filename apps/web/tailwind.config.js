/** @type {import('tailwindcss').Config} */
module.exports = {
  darkMode: ["class"],
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: {
          DEFAULT: "rgb(var(--canvas) / <alpha-value>)",
          elevated: "rgb(var(--canvas-elevated) / <alpha-value>)",
        },
        ink: {
          DEFAULT: "rgb(var(--ink) / <alpha-value>)",
          muted: "rgb(var(--ink-muted) / <alpha-value>)",
        },
        accent: {
          DEFAULT: "rgb(var(--accent) / <alpha-value>)",
          soft: "rgb(var(--accent-soft) / <alpha-value>)",
        },
        line: "rgb(var(--line) / <alpha-value>)",
        ok: "rgb(var(--ok) / <alpha-value>)",
        warn: "rgb(var(--warn) / <alpha-value>)",
        bad: "rgb(var(--bad) / <alpha-value>)",
      },
      fontFamily: {
        sans: ["var(--font-geist-sans)", "IBM Plex Sans", "Segoe UI", "sans-serif"],
        mono: ["var(--font-geist-mono)", "IBM Plex Mono", "Consolas", "monospace"],
        display: ["var(--font-geist-sans)", "IBM Plex Sans", "Segoe UI", "sans-serif"],
      },
      boxShadow: {
        panel: "0 1px 0 rgb(var(--line) / 0.8), 0 12px 40px rgb(0 0 0 / 0.08)",
      },
    },
  },
  plugins: [],
};
