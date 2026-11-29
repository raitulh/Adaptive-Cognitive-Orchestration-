import { DocArticleView } from "@/components/DocsBrowser";
import { findDocBySlug } from "@/lib/docs-catalog";

export default function GettingStartedAliasPage() {
  return <DocArticleView page={findDocBySlug("getting-started/quickstart")} />;
}
