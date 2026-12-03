import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import api from "@/services/api";
import type {
  AssetItem, EditorMeta, SampleData, SampleProposal, Template, TemplateInfo, TemplateList, TemplateVersion,
} from "@/components/features/proposal-editor/types";

const BASE = "/sales/proposal-templates/";

/** Links das imagens vêm relativos à API (com assinatura): completa com o endereço do backend. */
export function apiUrl(path: string | null | undefined) {
  if (!path) return "";
  if (/^https?:/.test(path)) return path;
  return `${import.meta.env.VITE_API_URL ?? ""}${path}`;
}

/** Modelos do PDF e o modelo de cada modo da calculadora (Configurações > Modelos de proposta). */
export function useTemplateList() {
  return useQuery({
    queryKey: ["proposal-templates"],
    queryFn: async () => (await api.get<TemplateList>(BASE)).data,
  });
}

export function useTemplate(key: string | undefined) {
  return useQuery({
    queryKey: ["proposal-template", key],
    queryFn: async () => (await api.get<TemplateInfo>(`${BASE}${key}/`)).data,
    enabled: !!key,
    refetchOnWindowFocus: false,
  });
}

export function useEditorMeta() {
  return useQuery({
    queryKey: ["proposal-templates-meta"],
    queryFn: async () => (await api.get<EditorMeta>(`${BASE}meta/`)).data,
    staleTime: Infinity,
  });
}

/** Valores dos campos para desenhar a página: exemplo da variante ou uma proposta de verdade. */
export function useSampleData(variant: string, proposalId: string | null) {
  return useQuery({
    queryKey: ["proposal-templates-sample", variant, proposalId],
    queryFn: async () =>
      (await api.get<SampleData>(`${BASE}sample/`, { params: proposalId ? { proposal: proposalId } : { variant } })).data,
    placeholderData: (previous) => previous,
    staleTime: 60_000,
  });
}

export function useSampleProposals(enabled: boolean) {
  return useQuery({
    queryKey: ["proposal-templates-sample-proposals"],
    queryFn: async () =>
      (await api.get<{ proposals: SampleProposal[] }>(`${BASE}sample/`, { params: { proposals: 1 } })).data.proposals,
    enabled,
    staleTime: 60_000,
  });
}

export function useAssets() {
  return useQuery({
    queryKey: ["proposal-assets"],
    queryFn: async () => (await api.get<{ uploaded: AssetItem[]; builtin: AssetItem[] }>("/sales/proposal-assets/")).data,
  });
}

export function useTemplateVersions(key: string | undefined, enabled: boolean) {
  return useQuery({
    queryKey: ["proposal-template-versions", key],
    queryFn: async () => (await api.get<{ versions: TemplateVersion[] }>(`${BASE}${key}/versions/`)).data.versions,
    enabled: !!key && enabled,
  });
}

function useInvalidateTemplates() {
  const queryClient = useQueryClient();
  return (key?: string) => {
    queryClient.invalidateQueries({ queryKey: ["proposal-templates"] });
    if (key) {
      queryClient.invalidateQueries({ queryKey: ["proposal-template-versions", key] });
    }
  };
}

export function useSaveTemplate(key: string | undefined) {
  const queryClient = useQueryClient();
  const invalidate = useInvalidateTemplates();
  return useMutation({
    mutationFn: async ({ template, baseUpdatedAt }: { template: Template; baseUpdatedAt: string | null }) =>
      (await api.put<TemplateInfo>(`${BASE}${key}/`, { template, base_updated_at: baseUpdatedAt })).data,
    onSuccess: (data) => {
      queryClient.setQueryData(["proposal-template", key], data);
      invalidate(key);
    },
  });
}

export function useCreateTemplate() {
  const invalidate = useInvalidateTemplates();
  return useMutation({
    mutationFn: async ({ name, copyFrom }: { name: string; copyFrom: string | null }) =>
      (await api.post<TemplateInfo>(BASE, { name, copy_from: copyFrom })).data,
    onSuccess: () => invalidate(),
  });
}

export function useRenameTemplate() {
  const queryClient = useQueryClient();
  const invalidate = useInvalidateTemplates();
  return useMutation({
    mutationFn: async ({ key, name }: { key: string; name: string }) =>
      (await api.patch<TemplateInfo>(`${BASE}${key}/`, { name })).data,
    onSuccess: (data, { key }) => {
      queryClient.setQueryData(["proposal-template", key], data);
      invalidate(key);
    },
  });
}

/** Modelo do Canva: volta ao padrão. Modelo criado: exclui. */
export function useResetTemplate() {
  const queryClient = useQueryClient();
  const invalidate = useInvalidateTemplates();
  return useMutation({
    mutationFn: async (key: string) => (await api.delete<TemplateInfo | { deleted: true }>(`${BASE}${key}/`)).data,
    onSuccess: (data, key) => {
      if ("template" in data) queryClient.setQueryData(["proposal-template", key], data);
      else queryClient.removeQueries({ queryKey: ["proposal-template", key] });
      invalidate(key);
    },
  });
}

export function useRestoreVersion(key: string | undefined) {
  const queryClient = useQueryClient();
  const invalidate = useInvalidateTemplates();
  return useMutation({
    mutationFn: async (versionId: string) =>
      (await api.post<TemplateInfo>(`${BASE}${key}/versions/${versionId}/restore/`)).data,
    onSuccess: (data) => {
      queryClient.setQueryData(["proposal-template", key], data);
      invalidate(key);
    },
  });
}

export function useSetModeTemplates() {
  const invalidate = useInvalidateTemplates();
  return useMutation({
    mutationFn: async (modes: Record<string, string>) =>
      (await api.put<{ modes: Record<string, string> }>(`${BASE}modes/`, modes)).data,
    onSuccess: () => invalidate(),
  });
}

export function useUploadAsset() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return (await api.post<AssetItem>("/sales/proposal-assets/", form)).data;
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["proposal-assets"] }),
  });
}

/** PDF de prévia com o modelo do editor (ainda não salvo). */
export async function previewTemplatePdf(template: Template, variant: string, proposalId: string | null) {
  const { data } = await api.post<Blob>(
    `${BASE}preview/`,
    { template, variant, proposal_id: proposalId },
    { responseType: "blob" },
  );
  return data;
}
