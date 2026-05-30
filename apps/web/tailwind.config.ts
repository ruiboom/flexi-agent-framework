import type { Config } from "tailwindcss";

export default {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        bg: "#0b0d10",
        surface: "#13171c",
        border: "#252a31",
        muted: "#7a8290",
        text: "#e6e9ef",
        accent: "#7c5cff",
        accent2: "#41d1ff",
        ok: "#3ddc97",
        warn: "#ffce5c",
        err: "#ff6b7a",
      },
      fontFamily: {
        sans: ["ui-sans-serif", "system-ui", "-apple-system", "Segoe UI", "Roboto", "Inter", "sans-serif"],
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "Consolas", "monospace"],
      },
    },
  },
  plugins: [],
} satisfies Config;
