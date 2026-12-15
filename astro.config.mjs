import { defineConfig, fontProviders } from 'astro/config';
import sitemap from '@astrojs/sitemap';
import tailwindcss from '@tailwindcss/vite';
import sandboxDocsLinks from './src/plugins/sandbox-docs-links.mjs';
import { satteri } from '@astrojs/markdown-satteri';

// https://astro.build/config
export default defineConfig({
  site: 'https://ailab.gc.cuny.edu',
  base: '/',
  redirects: { '/games': 'https://tools.ailab.gc.cuny.edu/games/' },
  // Amplify restores node_modules between builds. Do not restore previously
  // rendered Markdown when a link transformation changes but the source does not.
  cacheDir: './.astro/cache',
  // The arcade shortcut and legacy guide URLs forward visitors to their canonical locations.
  // The /subscribe/ pages only serve emailed links and are noindex.
  integrations: [sitemap({ filter: (page) => !/^\/(?:games\/?$|(?:sandbox|stem-splitter|systems-mapping)-docs\/|subscribe\/)/.test(new URL(page).pathname) })],
  markdown: { processor: satteri({ hastPlugins: [sandboxDocsLinks] }) },
  // Fonts are downloaded at build time and served same-origin from /_astro/fonts/
  // with preload links, so the first paint already has them (no fallback flash).
  fonts: [
    {
      provider: fontProviders.google(),
      name: 'Inter',
      cssVariable: '--font-inter',
      weights: ['400 700'],
      styles: ['normal'],
      subsets: ['latin'],
      fallbacks: ['sans-serif'],
    },
    {
      provider: fontProviders.google(),
      name: 'Outfit',
      cssVariable: '--font-outfit',
      weights: ['400 800'],
      styles: ['normal'],
      subsets: ['latin'],
      fallbacks: ['sans-serif'],
    },
  ],
  vite: {
    plugins: [tailwindcss()]
  }
});
