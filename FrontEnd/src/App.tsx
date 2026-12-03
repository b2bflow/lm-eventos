import { Toaster } from "@/components/ui/toaster";
import { Toaster as Sonner } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Routes, Route, Navigate, useParams } from "react-router-dom";
import { ErrorBoundary } from "@/components/common/ErrorBoundary";

import Login from "./pages/LoginScreen";
import Index from "./pages/Index";
import UserDashboard from "./pages/UserDashboard";
import WhatsApp from "./pages/WhatsApp"; 
import Leads from "./pages/Leads"; 
import NotFound from "./pages/NotFound";
import Settings from "@/pages/Settings";
import Funil from "@/pages/Funil";
import Contatos from "@/pages/Contatos";
import Calculadora from "@/pages/Calculadora";
import Estoque from "@/pages/Estoque";
import Agenda from "@/pages/Agenda";
import ProposalTemplateEditor from "@/pages/ProposalTemplateEditor";

const queryClient = new QueryClient();

const PrivateRoute = ({ children, adminOnly = false }: { children: React.ReactNode; adminOnly?: boolean }) => {
  const token = localStorage.getItem("accessToken");
  const isAdmin = localStorage.getItem("is_staff") === "true";

  if (!token) {
    window.location.href = "/login"; 
    return null;
  }

  if (adminOnly && !isAdmin) {
    return <Navigate to="/user" replace />;
  }

  return <>{children}</>;
};

const isAuthenticated = () => !!localStorage.getItem("accessToken");

// Links da antiga página do lead: o lead agora abre em popup sobre o funil.
const LeadPageRedirect = () => {
  const { id } = useParams();
  return <Navigate to={`/funil?lead=${id}`} replace />;
};

const App = () => (
  <ErrorBoundary>
    <QueryClientProvider client={queryClient}>
      <TooltipProvider>
        <Toaster />
        <Sonner />
        <BrowserRouter>
          <Routes>
            <Route path="/" element={isAuthenticated() ? <Navigate to="/admin" /> : <Navigate to="/login" />} />
            <Route path="/login" element={<Login />} />
            <Route path="/admin" element={<PrivateRoute adminOnly><Index /></PrivateRoute>} />
            <Route path="/user" element={<PrivateRoute><UserDashboard /></PrivateRoute>} />
            <Route path="/whatsapp" element={<PrivateRoute><WhatsApp /></PrivateRoute>} />
            <Route path="/leads" element={<PrivateRoute><Leads /></PrivateRoute>} />
            <Route path="/funil" element={<PrivateRoute><Funil /></PrivateRoute>} />
            <Route path="/funil/lead/:id" element={<LeadPageRedirect />} />
            <Route path="/contatos" element={<PrivateRoute><Contatos /></PrivateRoute>} />
            <Route path="/calculadora" element={<PrivateRoute><Calculadora /></PrivateRoute>} />
            <Route path="/estoque" element={<PrivateRoute><Estoque /></PrivateRoute>} />
            <Route path="/agenda" element={<PrivateRoute><Agenda /></PrivateRoute>} />
            <Route path="/configuracoes" element={<PrivateRoute><Settings /></PrivateRoute>} />
            <Route path="/configuracoes/modelos/:key" element={<PrivateRoute adminOnly><ProposalTemplateEditor /></PrivateRoute>} />
          
            <Route path="*" element={<NotFound />} />
          </Routes>
        </BrowserRouter>
      </TooltipProvider>
    </QueryClientProvider>
  </ErrorBoundary>
);

export default App;