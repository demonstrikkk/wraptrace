import type { Config } from "tailwindcss";

export default {
  darkMode: ["class"],
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        graphite: {
          950: "#0a0b0d",
          925: "#0d0f12",
          900: "#101317",
          850: "#14181d",
          800: "#191e24",
          750: "#1e242b",
          700: "#252c34",
          600: "#333c46",
          500: "#47525e",
        },
        ivory: {
          50: "#faf7f0",
          100: "#f2ecdf",
          200: "#e6dccb",
          300: "#d1c4af",
          400: "#afa28e",
          500: "#8a7f70",
          600: "#6a6156",
        },
        brass: {
          50: "#fbf4e2",
          100: "#f4e6c1",
          200: "#e8cd8f",
          300: "#d7b05d",
          400: "#c59a3f",
          500: "#a97d2f",
          600: "#876127",
        },
        sage: {
          50: "#eef5ef",
          100: "#d9e8dc",
          200: "#b6d1bb",
          300: "#8fb598",
          400: "#6b9876",
          500: "#4f7b5c",
          600: "#3e6249",
        },
        rust: {
          50: "#fbeeeb",
          100: "#f4d5cf",
          200: "#e5a99d",
          300: "#d5806f",
          400: "#c46452",
          500: "#a84d3d",
          600: "#863c30",
        },
        steel: {
          100: "#d6e0e8",
          200: "#b3c2cf",
          300: "#8799aa",
          400: "#647788",
          500: "#4b5c6b",
        },
      },
      fontFamily: {
        sans: [
          "Inter",
          "ui-sans-serif",
          "system-ui",
          "-apple-system",
          "Segoe UI",
          "Roboto",
          "Helvetica Neue",
          "Arial",
          "sans-serif",
        ],
        mono: [
          "JetBrains Mono",
          "IBM Plex Mono",
          "ui-monospace",
          "SFMono-Regular",
          "SF Mono",
          "Menlo",
          "Consolas",
          "Liberation Mono",
          "monospace",
        ],
      },
      fontSize: {
        "2xs": ["0.6875rem", { lineHeight: "1rem", letterSpacing: "0.08em" }],
      },
      borderRadius: {
        xs: "3px",
        sm: "5px",
        DEFAULT: "7px",
        md: "9px",
        lg: "12px",
        xl: "16px",
      },
      boxShadow: {
        panel: "0 1px 0 rgba(255,255,255,0.03) inset, 0 18px 50px rgba(0,0,0,0.28)",
        brass: "0 0 0 1px rgba(197,154,63,0.35), 0 0 30px rgba(197,154,63,0.12)",
      },
      backgroundImage: {
        "graphite-fade":
          "radial-gradient(1100px 520px at 12% -12%, rgba(197,154,63,0.09), transparent 58%), radial-gradient(900px 460px at 98% 2%, rgba(107,152,118,0.06), transparent 55%), linear-gradient(180deg, #0e1114 0%, #0a0b0d 100%)",
        "card-sheen":
          "linear-gradient(180deg, rgba(255,255,255,0.028) 0%, rgba(255,255,255,0.006) 45%, rgba(0,0,0,0.05) 100%)",
        "hairline":
          "linear-gradient(90deg, transparent, rgba(230,220,203,0.16), transparent)",
      },
      keyframes: {
        "pulse-soft": {
          "0%, 100%": { opacity: "1" },
          "50%": { opacity: "0.35" },
        },
        "slide-up": {
          from: { opacity: "0", transform: "translateY(6px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
        shimmer: {
          "100%": { transform: "translateX(100%)" },
        },
        "command-scan": {
          "0%, 55%": { transform: "translateX(-120%)" },
          "80%, 100%": { transform: "translateX(120%)" },
        },
        "rise-in": {
          from: { opacity: "0", transform: "translateY(10px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
        "glow-breathe": {
          "0%, 100%": { opacity: "0.35" },
          "50%": { opacity: "0.8" },
        },
      },
      animation: {
        "pulse-soft": "pulse-soft 1.8s ease-in-out infinite",
        "slide-up": "slide-up 260ms ease-out both",
        shimmer: "shimmer 1.8s infinite",
        "command-scan": "command-scan 7s ease-in-out infinite",
        "rise-in": "rise-in 480ms cubic-bezier(0.16, 1, 0.3, 1) both",
        "glow-breathe": "glow-breathe 4.5s ease-in-out infinite",
      },
    },
  },
  plugins: [],
} satisfies Config;
