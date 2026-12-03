import { useState, useEffect } from "react";
import { useSearchParams } from "react-router-dom";
import { Sidebar } from "@/components/layout/Sidebar";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { User, Users, Key, DollarSign, Tags, LayoutTemplate } from "lucide-react";
import { ProfileSettings } from "@/components/features/settings/ProfileSettings";
import { SystemSettings } from "@/components/features/settings/SystemSettings";
import { TeamSettings } from "@/components/features/settings/TeamSettings";
import { PriceSettings } from "@/components/features/settings/PriceSettings";
import { TagSettings } from "@/components/features/settings/TagSettings";
import { ProposalTemplatesSettings } from "@/components/features/settings/ProposalTemplatesSettings";

const TABS = ["profile", "team", "prices", "modelos", "tags", "system"];

export default function Settings() {
  const [isAdmin, setIsAdmin] = useState(false);
  // ?tab=modelos volta direto para a aba (ex.: ao sair do editor de modelos)
  const [searchParams, setSearchParams] = useSearchParams();
  const requested = searchParams.get("tab");
  const tab = requested && TABS.includes(requested) ? requested : "profile";

  useEffect(() => {
    const isStaff = localStorage.getItem("is_staff") === "true";
    setIsAdmin(isStaff);
  }, []);

  return (
    <div className="flex h-screen w-full bg-background overflow-hidden">
      <Sidebar />
      <div className="flex-1 flex flex-col min-w-0 h-full overflow-hidden bg-background/50">
        
        {/* Header Simples */}
        <header className="h-16 px-8 border-b border-border/50 flex items-center justify-between bg-background/80 backdrop-blur-xl">
          <h1 className="text-xl font-bold bg-clip-text text-transparent bg-gradient-to-r from-primary to-purple-600">
            Configurações do Sistema
          </h1>
        </header>

        {/* Conteúdo com Tabs */}
        <div className="flex-1 overflow-y-auto p-8">
          <div className="max-w-5xl mx-auto">
            <Tabs
              value={tab}
              onValueChange={(value) => setSearchParams(value === "profile" ? {} : { tab: value }, { replace: true })}
              className="w-full space-y-6"
            >
              
              <TabsList className="bg-secondary/30 border border-border/50 p-1 h-auto min-h-12 flex-wrap justify-start rounded-xl backdrop-blur-md">
                <TabsTrigger value="profile" className="rounded-lg data-[state=active]:bg-background data-[state=active]:shadow-sm transition-all gap-2">
                  <User className="w-4 h-4" /> Meu Perfil
                </TabsTrigger>
                
                {isAdmin && (
                  <>
                    <TabsTrigger value="team" className="rounded-lg data-[state=active]:bg-background data-[state=active]:shadow-sm transition-all gap-2">
                      <Users className="w-4 h-4" /> Equipe
                    </TabsTrigger>
                    <TabsTrigger value="prices" className="rounded-lg data-[state=active]:bg-background data-[state=active]:shadow-sm transition-all gap-2">
                      <DollarSign className="w-4 h-4" /> Valores
                    </TabsTrigger>
                    <TabsTrigger value="modelos" className="rounded-lg data-[state=active]:bg-background data-[state=active]:shadow-sm transition-all gap-2">
                      <LayoutTemplate className="w-4 h-4" /> Modelos de proposta
                    </TabsTrigger>
                    <TabsTrigger value="tags" className="rounded-lg data-[state=active]:bg-background data-[state=active]:shadow-sm transition-all gap-2">
                      <Tags className="w-4 h-4" /> Tags
                    </TabsTrigger>
                    <TabsTrigger value="system" className="rounded-lg data-[state=active]:bg-background data-[state=active]:shadow-sm transition-all gap-2">
                      <Key className="w-4 h-4" /> Integrações & API
                    </TabsTrigger>
                  </>
                )}
              </TabsList>

              {/* CONTEÚDO DAS ABAS */}
              
              <TabsContent value="profile" className="animate-in fade-in slide-in-from-bottom-4 duration-500">
                <ProfileSettings />
              </TabsContent>

              {isAdmin && (
                <>
                  <TabsContent value="team" className="animate-in fade-in slide-in-from-bottom-4 duration-500">
                    <TeamSettings />
                  </TabsContent>
                  <TabsContent value="prices" className="animate-in fade-in slide-in-from-bottom-4 duration-500">
                    <PriceSettings />
                  </TabsContent>
                  <TabsContent value="modelos" className="animate-in fade-in slide-in-from-bottom-4 duration-500">
                    <ProposalTemplatesSettings />
                  </TabsContent>
                  <TabsContent value="tags" className="animate-in fade-in slide-in-from-bottom-4 duration-500">
                    <TagSettings />
                  </TabsContent>
                  <TabsContent value="system" className="animate-in fade-in slide-in-from-bottom-4 duration-500">
                    <SystemSettings />
                  </TabsContent>
                </>
              )}

            </Tabs>
          </div>
        </div>
      </div>
    </div>
  );
}