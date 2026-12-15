import { getPublishedPosts } from '../../lib/blog';

// JSON Feed 1.1 (https://jsonfeed.org/version/1.1/). The blog email service
// polls it; `_cail.newsletter` tells it which posts to mail.
export async function GET(context) {
  const site = context.site ?? new URL('https://ailab.gc.cuny.edu');
  const posts = await getPublishedPosts();
  const feed = {
    version: 'https://jsonfeed.org/version/1.1',
    title: 'CUNY AI Lab Blog',
    home_page_url: new URL('/blog/', site).href,
    feed_url: new URL('/blog/feed.json', site).href,
    description:
      'Updates and reflections from the CUNY AI Lab on building AI infrastructure, tools, and teaching resources for the City University of New York.',
    language: 'en-US',
    _cail: {
      about: 'https://github.com/CUNY-AI-Lab/CUNY-AI-Lab-website/blob/main/AGENTS.md',
    },
    items: posts.map((post) => {
      const url = new URL(`/blog/${post.id}/`, site).href;
      return {
        id: url,
        url,
        title: post.data.title,
        summary: post.data.description,
        content_text: post.data.description,
        date_published: post.data.pubDate.toISOString(),
        authors: post.data.authors.map((name) => ({ name })),
        tags: post.data.tags ?? [],
        _cail: { newsletter: post.data.newsletter },
      };
    }),
  };
  return new Response(JSON.stringify(feed, null, 2), {
    headers: { 'Content-Type': 'application/feed+json; charset=utf-8' },
  });
}
