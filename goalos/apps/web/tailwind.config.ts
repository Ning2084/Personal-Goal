import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#1F1E1A",
        moss: "#1F4E3D",
        fern: "#173B2E",
        sand: "#F4F1EA",
        amber: "#B9382C",
        tide: "#E7F2EC",
        paper: "#F4F1EA",
        sheet: "#FCFBF8",
        line: "#E2DDD2",
        muted: "#666259",
        faint: "#969084",
        accent: "#1F4E3D",
        danger: "#B9382C",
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
