"use client";

import type { ReactNode } from "react";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api, MeResponse, Project } from "@/lib/api";

type WorkspaceContextValue = {
  me: MeResponse | null;
  projects: Project[];
  projectId: string;
  setProjectId: (id: string) => void;
  environment: string;
  setEnvironment: (env: string) => void;
  switchOrganization: (orgId: string) => Promise<void>;
  refreshWorkspace: () => Promise<void>;
  loading: boolean;
};

const WorkspaceContext = createContext<WorkspaceContextValue | null>(null);

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [me, setMe] = useState<MeResponse | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectId, setProjectId] = useState("");
  const [environment, setEnvironment] = useState("development");
  const [loading, setLoading] = useState(true);

  const loadWorkspace = useCallback(async () => {
    try {
      const [meData, projectList] = await Promise.all([
        api<MeResponse>("/api/v1/auth/me"),
        api<Project[]>("/api/v1/projects"),
      ]);
      setMe(meData);
      setProjects(projectList);
      setProjectId((prev) => {
        if (prev && projectList.some((p) => p.id === prev)) return prev;
        return projectList[0]?.id || "";
      });
    } catch {
      router.replace("/sign-in");
    } finally {
      setLoading(false);
    }
  }, [router]);

  useEffect(() => {
    loadWorkspace();
  }, [loadWorkspace]);

  const switchOrganization = useCallback(
    async (orgId: string) => {
      await api(`/api/v1/organizations/${orgId}/switch`, { method: "POST" });
      setProjectId("");
      await loadWorkspace();
    },
    [loadWorkspace]
  );

  return (
    <WorkspaceContext.Provider
      value={{
        me,
        projects,
        projectId,
        setProjectId,
        environment,
        setEnvironment,
        switchOrganization,
        refreshWorkspace: loadWorkspace,
        loading,
      }}
    >
      {children}
    </WorkspaceContext.Provider>
  );
}

export function useWorkspace() {
  const ctx = useContext(WorkspaceContext);
  if (!ctx) throw new Error("useWorkspace must be used inside WorkspaceProvider");
  return ctx;
}
