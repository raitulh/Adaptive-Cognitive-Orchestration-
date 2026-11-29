import { DocArticleView } from "@/components/DocsBrowser";
import { findDocBySlug } from "@/lib/docs-catalog";

export default function ApiAliasPage() {
  return <DocArticleView page={findDocBySlug("api/overview")} />;
}
