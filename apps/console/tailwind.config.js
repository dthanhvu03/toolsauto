/** Bảng màu Mộc: xanh lá bản mệnh + navy / xanh dương. Không dùng trắng-xám-bạc hay cam đỏ làm màu chính. */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Manrope Variable", "system-ui", "sans-serif"],
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
      colors: {
        bg: "#ecf5ef",
        paper: "#f8fcfa",
        card: "#ffffff",
        ink: "#0c2a22",
        muted: "#4f6e64",
        line: "#d3e6da",
        soft: "#e2f0e8",
        leaf: { DEFAULT: "#0a7f50", deep: "#08693f", soft: "#d4efe0" },
        mint: "#7ff0b9",
        water: { DEFAULT: "#1c58a6", soft: "#deeaf8" },
        navy: { DEFAULT: "#0b2a3a", 2: "#123f52", 3: "#1b5568" },
        warn: { DEFAULT: "#7a5200", soft: "#fbf0cf" },
        danger: { DEFAULT: "#9f1f2b", soft: "#fbe3e4" },
      },
      borderRadius: { xl: "14px", "2xl": "20px" },
      boxShadow: {
        card: "0 1px 2px #0b2a3a10, 0 10px 24px -16px #0b2a3a40",
        pop: "0 20px 48px -18px #0b2a3a66",
      },
    },
  },
  plugins: [],
};
