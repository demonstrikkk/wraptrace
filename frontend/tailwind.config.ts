import type { Config } from "tailwindcss";

/**
 * Colour tokens are CSS variables declared in `src/index.css` (`:root`) as
 * space-separated RGB channels, so Tailwind opacity modifiers such as
 * `bg-graphite-900/80` keep working.
 */
const token = (name: string) => `rgb(var(--${name}) / <alpha-value>)`;

const scale = (family: string, steps: number[]) =>
  Object.fromEntries(steps.map((step) => [step, token(`${family}-${step}`)]));

export default {
  darkMode: ["class"],
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        graphite: scale("graphite", [950, 925, 900, 850, 800, 750, 700, 600, 500, 400, 300, 200, 100, 50]),
        ivory: {
          50: "#faf7f0",
          100: "#f2ecdf",
          200: "#e6dccb",
          300: "#d1c4af",
          400: "#afa28e",
          500: "#8a7f70",
          600: "#6a6156",
        },
        brass: scale("brass", [50, 100, 200, 300, 400, 500, 600]),
        sage: scale("sage", [50, 100, 200, 300, 400, 500, 600]),
        rust: scale("rust", [50, 100, 200, 300, 400, 500, 600]),
        focus: "var(--focus-ring)",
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
          "Geist",
          "Geist Sans",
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
          "Geist Mono",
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
      // Motion: bare `transition*` utilities default to 150ms; new UI should not
      // exceed `duration-200` (design §5.1).
      transitionDuration: {
        DEFAULT: "150ms",
      },
      transitionTimingFunction: {
        DEFAULT: "cubic-bezier(0.2, 0, 0, 1)",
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
        "slide-up": "slide-up 200ms ease-out both",
        shimmer: "shimmer 1.8s infinite",
        "command-scan": "command-scan 7s ease-in-out infinite",
        "rise-in": "rise-in 200ms cubic-bezier(0.16, 1, 0.3, 1) both",
        "glow-breathe": "glow-breathe 4.5s ease-in-out infinite",
      },
    },
  },
  plugins: [],
} satisfies Config;
