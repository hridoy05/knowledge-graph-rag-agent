import { AppShell } from "@/components/app-shell";
import { DocumentDetailView } from "@/components/document-detail-view";

export default async function DocumentDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return (
    <AppShell>
      <DocumentDetailView documentId={id} />
    </AppShell>
  );
}
