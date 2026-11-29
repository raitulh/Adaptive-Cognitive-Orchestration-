import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{js,ts,jsx,tsx,mdx}", "./components/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        paper: "#FBF8F2",
        beige: "#F6F0E6",
        peach: "#F2A078",
        blush: "#F4C6C3",
        ink: "#1E1915",
        muted: "#74675D",
        line: "#E7DCCF",
      },
      fontFamily: {
        sans: ['"Google Sans"', "ui-sans-serif", "system-ui", "sans-serif"],
        display: ['"Google Sans"', "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ['"Google Sans"', "ui-sans-serif", "system-ui", "sans-serif"],
      },
    },
  },
  plugins: [],
};

export default config;
