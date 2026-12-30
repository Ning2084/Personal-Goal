import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#1C1C1C",
        moss: "#1C1C1C",
        fern: "#000000",
        sand: "#F7F7F8",
        amber: "#C2412D",
        tide: "#EEF3FF",
        paper: "#F7F7F8",
        sheet: "#FFFFFF",
        line: "#E6E6E8",
        muted: "#5C5C5C",
        faint: "#6E6E6E",
        accent: "#1C1C1C",
        danger: "#C2412D",
      },
      fontFamily: {
        sans: ["var(--font-sans)", "PingFang SC", "Microsoft YaHei", "sans-serif"],
        mono: ["ui-monospace", "JetBrains Mono", "Sarasa Mono SC", "monospace"],
      },
      boxShadow: {
        paper: "0 1px 0 rgba(28, 25, 23, 0.06)",
      },
      borderRadius: {
        card: "10px",
      },
    },
  },
  plugins: [],
};

export default config;
