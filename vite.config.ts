import react from '@vitejs/plugin-react';
import autoprefixer from 'autoprefixer';
import tailwindcss from 'tailwindcss';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [react()],

  // Emit `new Worker(new URL(...), { type: 'module' })` as a real ES module worker.
  worker: {
    format: 'es',
  },

  // Tailwind is configured here, so no separate PostCSS or Tailwind config files are needed.
  css: {
    postcss: {
      plugins: [
        tailwindcss({
          content: ['./index.html', './src/**/*.{ts,tsx}'],
          theme: {
            extend: {
              // Every text and background pair used on the page meets WCAG 2.2 AA (4.5:1, or 3:1
              // for control borders). Check the contrast before changing one.
              colors: {
                page: '#f4f6f9',
                line: '#cfd6e0',
                control: '#5c6b80',
                ink: '#1b2533',
                muted: '#46546a',
                navy: { DEFAULT: '#17365c', dark: '#0f2440', pale: '#e9eff6' },
                urgent: '#a3262c',
                soon: { DEFAULT: '#7a4300', pale: '#fcefdc' },
              },
              fontFamily: {
                sans: ['"Overpass Variable"', 'Arial', 'sans-serif'],
              },
            },
          },
          plugins: [],
        }),
        autoprefixer(),
      ],
    },
  },

  build: {
    outDir: 'dist',
    target: 'es2022',
  },
});
