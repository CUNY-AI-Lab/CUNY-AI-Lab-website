import rss from '@astrojs/rss';
import { getPublishedPosts } from '../lib/blog';

export async function GET(context) {
  const posts = await getPublishedPosts();

  return rss({
    title: 'CUNY AI Lab Blog',
    description:
      'Updates and reflections from the CUNY AI Lab on building AI infrastructure, tools, and teaching resources for the City University of New York.',
    site: context.site,
    items: posts.map((post) => ({
      title: post.data.title,
      description: post.data.description,
      pubDate: post.data.pubDate,
      link: `/blog/${post.id}/`,
      author: post.data.authors.join(', '),
      categories: post.data.tags,
    })),
  });
}
