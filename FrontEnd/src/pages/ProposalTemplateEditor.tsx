import { Navigate, useParams } from "react-router-dom";
import { ProposalEditor } from "@/components/features/proposal-editor/ProposalEditor";

/** /configuracoes/modelos/:key: editor visual de um modelo do PDF da proposta (tela cheia, só admin). */
export default function ProposalTemplateEditor() {
  const { key } = useParams();
  if (!key) return <Navigate to="/configuracoes?tab=modelos" replace />;
  return <ProposalEditor key={key} templateKey={key} />;
}
