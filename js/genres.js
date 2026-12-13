/**
 * StoryGen AI — Genre Catalog Metadata
 * Matches the 10 allowed genres enforced by server.py
 */

export const GENRES = [
  {
    id: 'Pirate Adventure',
    slug: 'pirate-adventure',
    image: 'assets/genres/pirate-adventure.jpg',
    description: 'Uncharted islands, cursed compasses, stormy seas, and rival captains on the hunt for legend.',
  },
  {
    id: 'Horror',
    slug: 'horror',
    image: 'assets/genres/horror.jpg',
    description: 'Forgotten manors, whispering shadows, and unsettling truths waiting behind locked doors.',
  },
  {
    id: 'Fantasy',
    slug: 'fantasy',
    image: 'assets/genres/fantasy.jpg',
    description: 'Soaring citadels, ancient relics, fragile alliances, and magic shaped by every choice.',
  },
  {
    id: 'Mystery',
    slug: 'mystery',
    image: 'assets/genres/mystery.jpg',
    description: 'Foggy streets, cryptic letters, hidden motives, and puzzles that shift as you investigate.',
  },
  {
    id: 'Detective',
    slug: 'detective',
    image: 'assets/genres/detective.jpg',
    description: 'Sharp interrogations, quiet clues, cold cases, and high-stakes deductions in the rain.',
  },
  {
    id: 'Science Fiction',
    slug: 'science-fiction',
    image: 'assets/genres/science-fiction.jpg',
    description: 'Orbital stations, distant moons, rogue signals, and ethical choices at the edge of space.',
  },
  {
    id: 'Romance',
    slug: 'romance',
    image: 'assets/genres/romance.jpg',
    description: 'Unspoken feelings, chance encounters, heartfelt dilemmas, and bonds tested by time.',
  },
  {
    id: 'Survival',
    slug: 'survival',
    image: 'assets/genres/survival.jpg',
    description: 'Harsh wilderness, dwindling supplies, shifting weather, and critical calls to stay alive.',
  },
  {
    id: 'Action & Adventure',
    slug: 'action-adventure',
    image: 'assets/genres/action-adventure.jpg',
    description: 'Crumbling bridges, lost temples, daring escapes, and fast-paced quests across the wild.',
  },
  {
    id: 'Thriller',
    slug: 'thriller',
    image: 'assets/genres/thriller.jpg',
    description: 'Ticking clocks, secret identities, midnight pursuits, and twists around every corner.',
  },
];

export const getGenreById = (id) => GENRES.find((g) => g.id === id) || GENRES[2];
