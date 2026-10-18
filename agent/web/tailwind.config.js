/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        ink: '#17233b',
        muted: '#5b6678',
        paper: '#f2f4f0',
        panel: '#fbfcfa',
        rule: '#d6dcd2',
        pass: '#2b7a57',
        fail: '#c4372c',
        unv: '#a97618',
        live: '#2c4f9e',
      },
      fontFamily: {
        sans: ['"Instrument Sans Variable"', 'system-ui', 'sans-serif'],
        mono: ['"IBM Plex Mono"', 'ui-monospace', 'monospace'],
      },
    },
  },
  plugins: [],
}
