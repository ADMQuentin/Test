import { BrowserRouter, Navigate, Outlet, Route, Routes, useLocation, useParams } from 'react-router-dom';
import { AuthProvider, useAuth } from './lib/auth';
import { I18nProvider, useI18n } from './lib/i18n';
import LandingPage from './pages/LandingPage';
import { ProfileProvider } from './lib/profile';
import Layout from './components/Layout';
import ImportPage from './pages/ImportPage';
import DashboardPage from './pages/DashboardPage';
import ReviewPage from './pages/ReviewPage';
import AdminPage from './pages/AdminPage';
import EnvoiPage from './pages/EnvoiPage';
import FiabilitePage from './pages/FiabilitePage';
import AssistantPage from './pages/AssistantPage';
import SuccessFactorsPage from './pages/SuccessFactorsPage';
import PayrollCheckPage from './pages/PayrollCheckPage';
import EmployeeAnswerPage from './pages/EmployeeAnswerPage';
import DsnAnomaliesPage from './pages/DsnAnomaliesPage';
import ClosingSummaryPage from './pages/ClosingSummaryPage';
import RecettePage from './pages/RecettePage';
import BossPage from './pages/BossPage';
import ToolBuilderPage from './pages/ToolBuilderPage';
import SecurityLogPage from './pages/SecurityLogPage';
import PresentationPage from './pages/PresentationPage';

// Route guard: without a session every page leads to the landing page; once connected, the visitor returns where they were going.
function RequireAuth() {
  const { state } = useAuth();
  const { t } = useI18n();
  const location = useLocation();
  if (state === 'loading') return <div className="lp-loading" role="status" aria-label={t('auth.loading')}><span /></div>;
  if (state === 'out') return <Navigate to="/connexion" state={{ from: location }} replace />;
  return <Outlet />;
}

function LegacyReview() {
  const { id } = useParams<{ id: string }>();
  return <Navigate to={`/revue/${id}`} replace />;
}

export default function App() {
  return (
    <I18nProvider>
    <AuthProvider>
    <ProfileProvider>
    <BrowserRouter>
      <Routes>
        <Route path="/connexion" element={<LandingPage />} />
        <Route element={<RequireAuth />}>
        <Route element={<Layout />}>
          <Route index element={<Navigate to="/assistant" replace />} />
          <Route path="/assistant" element={<AssistantPage />} />
          <Route path="/successfactors" element={<SuccessFactorsPage />} />
          <Route path="/controle-paie" element={<PayrollCheckPage />} />
          <Route path="/reponse-salarie" element={<EmployeeAnswerPage />} />
          <Route path="/anomalies-dsn" element={<DsnAnomaliesPage />} />
          <Route path="/synthese-cloture" element={<ClosingSummaryPage />} />
          <Route path="/cahier-de-recette" element={<RecettePage />} />
          <Route path="/conventions-boss" element={<BossPage />} />
          <Route path="/outils-controle" element={<ToolBuilderPage />} />
          <Route path="/presentation" element={<PresentationPage />} />
          <Route path="/import" element={<ImportPage />} />
          <Route path="/file" element={<DashboardPage />} />
          <Route path="/revue/:id" element={<ReviewPage />} />
          <Route path="/envoi" element={<EnvoiPage />} />
          <Route path="/fiabilite" element={<FiabilitePage />} />
          <Route path="/parametres" element={<AdminPage />} />
          <Route path="/parametres/securite" element={<SecurityLogPage />} />

          {/* Anciennes adresses */}
          <Route path="/depot" element={<Navigate to="/import" replace />} />
          <Route path="/tableau-de-bord" element={<Navigate to="/file" replace />} />
          <Route path="/tableau-de-bord/:id" element={<LegacyReview />} />
          <Route path="/admin" element={<Navigate to="/parametres" replace />} />
          <Route path="*" element={<Navigate to="/assistant" replace />} />
        </Route>
        </Route>
      </Routes>
    </BrowserRouter>
    </ProfileProvider>
    </AuthProvider>
    </I18nProvider>
  );
}
