/** FraudShield design tokens. */
module.exports = {
  content: ["./app/templates/**/*.html", "./app/static/js/**/*.js"],
  theme: {
    extend: {
      colors: {
        paper: "#F5F3EC",
        surface: "#FFFFFF",
        sunken: "#ECE9DF",
        line: "#DDD9CC",
        ink: { DEFAULT: "#0E1512", soft: "#2A332E", muted: "#5A645E", faint: "#8A928C" },
        forest: {
          50: "#EAF3EE", 100: "#CFE3D8", 300: "#7FB59C", 500: "#1C6B50", 600: "#14573F",
          700: "#0B3D2E", 800: "#082E23", 900: "#061F18", 950: "#04150F",
        },
        lime: { DEFAULT: "#C8F169", soft: "#E4F8B4", deep: "#A4D23C" },
        good: { DEFAULT: "#1E7F4B", soft: "#DDF1E4" },
        warn: { DEFAULT: "#A9670B", soft: "#FBEFD5" },
        bad: { DEFAULT: "#B93822", soft: "#FBE4DE" },
        info: { DEFAULT: "#2A629B", soft: "#DFEAF6" },
      },
      fontFamily: {
        sans: ['"Inter Tight"', "ui-sans-serif", "system-ui", "Segoe UI", "sans-serif"],
        display: ['"Instrument Serif"', "ui-serif", "Georgia", "serif"],
        mono: ['"JetBrains Mono"', "ui-monospace", "Consolas", "monospace"],
      },
      fontSize: {
        "2xs": ["0.6875rem", { lineHeight: "1rem", letterSpacing: "0.04em" }],
        display: ["clamp(2.75rem, 6.2vw, 5.5rem)", { lineHeight: "0.98", letterSpacing: "-0.02em" }],
        title: ["clamp(2rem, 3.6vw, 3.25rem)", { lineHeight: "1.04", letterSpacing: "-0.015em" }],
      },
      borderRadius: { xl: "0.875rem", "2xl": "1.125rem", "3xl": "1.5rem" },
      boxShadow: {
        card: "0 1px 0 rgba(14,21,18,.04), 0 1px 2px rgba(14,21,18,.04)",
        lift: "0 1px 0 rgba(14,21,18,.04), 0 14px 32px -14px rgba(14,21,18,.22)",
        pop: "0 24px 60px -20px rgba(6,31,24,.45), 0 2px 6px rgba(6,31,24,.12)",
        ring: "0 0 0 4px rgba(28,107,80,.16)",
      },
      transitionTimingFunction: {
        spring: "cubic-bezier(.34,1.56,.64,1)",
        out: "cubic-bezier(.22,1,.36,1)",
      },
      keyframes: {
        shimmer: { "100%": { transform: "translateX(100%)" } },
        pulseDot: { "0%,100%": { opacity: "1", transform: "scale(1)" }, "50%": { opacity: ".45", transform: "scale(.8)" } },
        marquee: { to: { transform: "translateX(-50%)" } },
        spin: { to: { transform: "rotate(360deg)" } },
      },
      animation: {
        shimmer: "shimmer 1.4s infinite",
        "pulse-dot": "pulseDot 1.6s ease-in-out infinite",
        marquee: "marquee 32s linear infinite",
      },
    },
  },
  plugins: [],
};
