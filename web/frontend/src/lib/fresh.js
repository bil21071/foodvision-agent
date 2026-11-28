// Visual language for freshness and food, used everywhere.
export const FRESH = {
  fresh:   { label: 'Fresh',   emoji: '🌿', dot: 'bg-herb-500',   text: 'text-herb-500',   soft: 'bg-herb-50',   chip: 'bg-herb-500/10 text-herb-500 ring-1 ring-inset ring-herb-500/30', bar: 'bg-herb-500',   hex: '#9cff3d' },
  aging:   { label: 'Aging',   emoji: '⏳', dot: 'bg-carrot-500', text: 'text-carrot-500', soft: 'bg-carrot-50', chip: 'bg-carrot-500/10 text-carrot-500 ring-1 ring-inset ring-carrot-500/30', bar: 'bg-carrot-500', hex: '#ffae1f' },
  spoiled: { label: 'Spoiled', emoji: '⚠️', dot: 'bg-tomato-500', text: 'text-tomato-400', soft: 'bg-tomato-50', chip: 'bg-tomato-500/10 text-tomato-400 ring-1 ring-inset ring-tomato-500/30', bar: 'bg-tomato-500', hex: '#ff3d6e' },
  none:    { label: 'Shelf life', emoji: '📦', dot: 'bg-butter-500', text: 'text-butter-400', soft: 'bg-butter-50', chip: 'bg-butter-50 text-butter-400 ring-1 ring-inset ring-butter-500/30', bar: 'bg-butter-500', hex: '#2ee6ff' },
}
export const fresh = (label) => FRESH[label] || FRESH.none

// One picture per food the detector knows (and a few extra for items added by hand).
const EMOJI = {
  apple: '🍎', banana: '🍌', orange: '🍊', lemon: '🍋', lime: '🍋', avocado: '🥑', strawberry: '🍓', blueberry: '🫐',
  grapes: '🍇', tomato: '🍅', potato: '🥔', 'sweet potato': '🍠', carrot: '🥕', corn: '🌽', cabbage: '🥬', lettuce: '🥬',
  spinach: '🥬', 'green leaves': '🥬', cucumber: '🥒', capsicum: '🫑', 'green beans': '🫛', broccoli: '🥦', onion: '🧅',
  ginger: '🫚', garlic: '🧄', mushroom: '🍄', 'green chilly': '🌶️', chili: '🌶️', eggplant: '🍆',
  egg: '🥚', eggs: '🥚', milk: '🥛', butter: '🧈', cheese: '🧀', 'goat cheese': '🧀', yogurt: '🥛', 'fresh cream': '🍶',
  'heavy cream': '🍶', bread: '🍞', flour: '🌾', sugar: '🍬', chocolate: '🍫', chicken: '🍗', beef: '🥩', meat: '🥩',
  'ground beef': '🥩', ham: '🍖', shrimp: '🦐', prawn: '🦐', fish: '🐟', tofu: '🧊', rice: '🍚', soda: '🥤', juice: '🧃',
  leftovers: '🍱',
}
export const pretty = (name = '') => name.replace(/_/g, ' ')
export const title = (name = '') => pretty(name).replace(/\b\w/g, (c) => c.toUpperCase())
export const emoji = (name = '') => EMOJI[pretty(name).toLowerCase()] || EMOJI[pretty(name).toLowerCase().replace(/s$/, '')] || '🍽️'

export function daysText(days, label) {
  if (label === 'spoiled' || days == null || days < 0.5) return 'Use today'
  const n = Math.round(days)
  return n === 1 ? '1 day left' : `${n} days left`
}

export function daysTone(days) {
  if (days <= 1) return 'text-tomato-400'
  if (days <= 3) return 'text-carrot-500'
  return 'text-cocoa-500'
}
