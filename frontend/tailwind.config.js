/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      fontFamily: {
        serif: ['"Newsreader"', 'Georgia', 'serif'],
        display: ['"Cormorant Garamond"', 'Georgia', 'serif'],
        sans: ['"Plus Jakarta Sans"', 'system-ui', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'monospace'],
      },
      colors: {
        midnight: {
          950: '#070B14',
          900: '#0C1220',
          850: '#111A2E',
          800: '#16223B',
          700: '#1E2D4D',
        },
        ivory: {
          50: '#FCFBF7',
          100: '#F7F4EC',
          200: '#EFE9DA',
          300: '#E2D8C3',
        },
        gold: {
          300: '#F0D38E',
          400: '#DFB65F',
          500: '#C99A3B',
          600: '#A67A23',
        },
      },
    },
  },
  plugins: [],
}
