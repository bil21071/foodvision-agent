/** @type {import('tailwindcss').Config} */
// "Smart kitchen" theme: dark glass, a faint grid, and neon in the colours of fresh produce.
// The colour names are kept from the food palette (herb, tomato, carrot…) but tuned for a dark HUD.
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Space Grotesk Variable"', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        display: ['"Space Grotesk Variable"', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        orbit: ['"Orbitron Variable"', '"Space Grotesk Variable"', 'sans-serif'],
        mono: ['"JetBrains Mono Variable"', 'ui-monospace', 'SFMono-Regular', 'monospace'],
      },
      colors: {
        cream: { 50: '#0c121b', 100: '#080d14', 200: '#121b27', 300: '#1d2938', 400: '#2b3b50' },   // surfaces and lines
        cocoa: { 500: '#8597b0', 700: '#c4d2e6', 900: '#eaf3ff' },                                 // text
        oat: { 100: '#101823', 200: '#1a2431', 400: '#56677f', 500: '#7486a0', 600: '#93a4bc' },    // muted
        herb: { 50: '#0d1d10', 100: '#11291a', 200: '#1f4a26', 400: '#b8ff6a', 500: '#9cff3d', 600: '#8cf02c', 700: '#c9ff8f', 800: '#dcffb4', 900: '#05090a', 950: '#030607' },  // neon lime = fresh / primary
        tomato: { 50: '#260b14', 100: '#3b1120', 400: '#ff6d8f', 500: '#ff3d6e', 600: '#ff86a2' },  // neon red = spoiled
        carrot: { 50: '#271806', 100: '#3a2409', 400: '#ffc54d', 500: '#ffae1f', 600: '#ffc964' },  // neon amber = aging
        butter: { 50: '#061f27', 100: '#0a3340', 400: '#63e6ff', 500: '#2ee6ff' },                  // cyan = info
      },
      boxShadow: {
        card: '0 0 0 1px rgba(46,230,255,.05), 0 20px 50px -25px rgba(0,0,0,.9), inset 0 1px 0 rgba(255,255,255,.04)',
        lift: '0 0 0 1px rgba(46,230,255,.12), 0 18px 40px -16px rgba(0,0,0,.95)',
        neon: '0 0 18px rgba(156,255,61,.45)',
      },
      keyframes: {
        pulsedot: { '0%,100%': { opacity: 1 }, '50%': { opacity: 0.35 } },
        rise: { from: { opacity: 0, transform: 'translateY(8px)' }, to: { opacity: 1, transform: 'none' } },
        bob: { '0%,100%': { transform: 'translateY(0)' }, '50%': { transform: 'translateY(-3px)' } },
        scan: { '0%': { top: '-10%' }, '100%': { top: '110%' } },
        sheen: { '0%': { backgroundPosition: '200% 0' }, '100%': { backgroundPosition: '-200% 0' } },
        spin: { to: { transform: 'rotate(360deg)' } },
        spinrev: { to: { transform: 'rotate(-360deg)' } },
        glitch: { '0%,100%': { transform: 'none', opacity: 1 }, '92%': { transform: 'none' }, '93%': { transform: 'translate(-3px,1px) skewX(-8deg)' }, '95%': { transform: 'translate(3px,-1px)' }, '97%': { transform: 'none', opacity: .85 } },
        flicker: { '0%,100%': { opacity: 1 }, '50%': { opacity: .75 } },
        orb: { '0%,100%': { transform: 'scale(1)', filter: 'brightness(1)' }, '50%': { transform: 'scale(1.08)', filter: 'brightness(1.25)' } },
        fadeup: { from: { opacity: 0, transform: 'translateY(14px)', filter: 'blur(6px)' }, to: { opacity: 1, transform: 'none', filter: 'none' } },
      },
      animation: { pulsedot: 'pulsedot 1.4s ease-in-out infinite', rise: 'rise .25s ease-out', bob: 'bob 2.4s ease-in-out infinite',
                   scan: 'scan 3.2s linear infinite', sheen: 'sheen 3s linear infinite',
                   'spin-slow': 'spin 18s linear infinite', 'spin-rev': 'spinrev 24s linear infinite', 'spin-fast': 'spin 6s linear infinite',
                   glitch: 'glitch 4s infinite', flicker: 'flicker 2.4s ease-in-out infinite', orb: 'orb 2.2s ease-in-out infinite',
                   'orb-fast': 'orb .45s ease-in-out infinite', fadeup: 'fadeup .7s cubic-bezier(.2,.8,.2,1) both' },
    },
  },
  plugins: [],
}
