import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  darkMode: "class",
  theme: {
    extend: {
      colors: {
        background: "var(--bf-bg)",
        bf: {
          bg: "var(--bf-bg)",
          surface: "var(--bf-surface)",
          subtle: "var(--bf-surface-subtle)",
          elevated: "var(--bf-surface-elevated)",
          input: "var(--bf-input)",
          border: "var(--bf-border)",
          "border-strong": "var(--bf-border-strong)",
          text: "var(--bf-text)",
          secondary: "var(--bf-text-secondary)",
          muted: "var(--bf-text-muted)",
        },
        surface: {
          50: "#0f172a",
          100: "#131c31",
          200: "#18233c",
          300: "#1f2d4d",
        },
        brand: {
          50: "#eef2ff",
          100: "#e0e7ff",
          200: "#c7d2fe",
          300: "#a5b4fc",
          400: "#818cf8",
          500: "#6366f1",
          600: "#4f46e5",
          700: "#4338ca",
          800: "#3730a3",
          900: "#312e81",
        },
        accent: {
          purple: "#a855f7",
          cyan: "#06b6d4",
          emerald: "#10b981",
          amber: "#f59e0b",
        },
      },
      fontFamily: {
        sans: ["Inter", "-apple-system", "BlinkMacSystemFont", "Segoe UI", "Roboto", "sans-serif"],
      },
    },
  },
  plugins: [],
};

export default config;
