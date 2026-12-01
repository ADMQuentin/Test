import type { Config } from 'tailwindcss';
import animate from 'tailwindcss-animate';

// Aucune couleur en dur : tout passe par les variables CSS de index.css.
export default {
  darkMode: ['class'],
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    container: {
      center: true,
      padding: '1rem',
      screens: { '2xl': '1400px' },
    },
    extend: {
      fontFamily: {
        sans: [
          '"Urbanist Variable"',
          'Urbanist',
          '"Inter Variable"',
          'Inter',
          'ui-sans-serif',
          'system-ui',
          '-apple-system',
          'sans-serif',
        ],
      },
      colors: {
        border: 'hsl(var(--border))',
        input: 'hsl(var(--input))',
        ring: 'hsl(var(--ring))',
        background: 'hsl(var(--background))',
        foreground: 'hsl(var(--foreground))',
        primary: {
          DEFAULT: 'hsl(var(--primary))',
          foreground: 'hsl(var(--primary-foreground))',
        },
        secondary: {
          DEFAULT: 'hsl(var(--secondary))',
          foreground: 'hsl(var(--secondary-foreground))',
        },
        destructive: {
          DEFAULT: 'hsl(var(--destructive))',
          foreground: 'hsl(var(--destructive-foreground))',
        },
        muted: {
          DEFAULT: 'hsl(var(--muted))',
          foreground: 'hsl(var(--muted-foreground))',
        },
        accent: {
          DEFAULT: 'hsl(var(--accent))',
          foreground: 'hsl(var(--accent-foreground))',
        },
        card: {
          DEFAULT: 'hsl(var(--card))',
          foreground: 'hsl(var(--card-foreground))',
        },
        violet: {
          50:  'var(--violet-50)',
          100: 'var(--violet-100)',
          200: 'var(--violet-200)',
          300: 'var(--violet-300)',
          400: 'var(--violet-400)',
          500: 'var(--violet-500)',
          600: 'var(--violet-600)',
          700: 'var(--violet-700)',
          800: 'var(--violet-800)',
          900: 'var(--violet-900)',
        },
        navy: {
          50:  'var(--navy-50)',
          100: 'var(--navy-100)',
          200: 'var(--navy-200)',
          300: 'var(--navy-300)',
          400: 'var(--navy-400)',
          500: 'var(--navy-500)',
          600: 'var(--navy-600)',
          700: 'var(--navy-700)',
          800: 'var(--navy-800)',
          900: 'var(--navy-900)',
        },
        orange: { accent: 'var(--accent-orange)' },
        page: 'var(--page-bg)',
        surface: 'var(--surface)',
        status: {
          valide:   { DEFAULT: 'var(--st-valide-fg)',   bg: 'var(--st-valide-bg)' },
          verifier: { DEFAULT: 'var(--st-verifier-fg)', bg: 'var(--st-verifier-bg)' },
          bloquant: { DEFAULT: 'var(--st-bloquant-fg)', bg: 'var(--st-bloquant-bg)' },
          encours:  { DEFAULT: 'var(--st-encours-fg)',  bg: 'var(--st-encours-bg)' },
        },
        // Alias hérités (composants existants)
        hrp: {
          violet:     'var(--violet-600)',
          dark:       'var(--violet-700)',
          deep:       'var(--violet-800)',
          navy:       'var(--navy-900)',
          light:      'var(--violet-50)',
          secondary:  'var(--navy-100)',
          border:     'var(--navy-200)',
          orange:     'var(--accent-orange)',
          secondary2: 'var(--navy-500)',
        },
      },
      borderRadius: {
        lg: 'var(--radius)',
        md: 'calc(var(--radius) - 2px)',
        sm: 'calc(var(--radius) - 4px)',
        card: 'var(--radius-card)',
        field: 'var(--radius-field)',
        pill: '100px',
      },
      height: { field: 'var(--field-height)' },
      boxShadow: { raised: 'var(--shadow-raised)' },
      transitionDuration: { DEFAULT: '250ms' },
      transitionTimingFunction: { DEFAULT: 'cubic-bezier(.4, 0, .2, 1)' },
      keyframes: {
        'fade-in': {
          '0%':   { opacity: '0', transform: 'translateY(6px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        'slide-up': {
          '0%':   { opacity: '0', transform: 'translateY(20px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
      },
      animation: {
        'fade-in':  'fade-in 300ms ease-out both',
        'slide-up': 'slide-up 400ms ease-out both',
      },
    },
  },
  plugins: [animate],
} satisfies Config;
