import { DocArticleView } from "@/components/DocsBrowser";
import { findDocBySlug } from "@/lib/docs-catalog";

export default async function DynamicDocPage({ params }: { params: Promise<{ slug: string[] }> }) {
  const { slug } = await params;
  const page = findDocBySlug(slug.join("/"));
  return <DocArticleView page={page} />;
}
