import { Suspense, lazy, useState, useEffect, useCallback, useRef } from 'react';
import { firstScenario, isSampleRun, normalizeResponse } from './runDisplay';
import Icon from './Icon';
import { API_ENDPOINTS, getCsrfToken } from './api';
import { enrichLiveRun, isLiveRun } from './multiAgentRuntime';
import './App.css';
import './trace-enhancements.css';
import './enterprise.css';
import './finale.css';

const routeLoaders = {
  WorkspaceShell: () => import('./WorkspaceShell'),
  Homepage: () => import('./Homepage'),
  AuthModal: () => import('./AuthModal'),
  WorkspaceHub: () => import('./WorkspaceHub'),
  EvaluationConsole: () => import('./EvaluationConsole'),
  ScenarioLibrary: () => import('./ScenarioLibrary'),
  TraceExplorer: () => import('./TraceExplorer'),
  EvaluationHistory: () => import('./EvaluationHistory'),
  AgentStudioWorkspace: () => import('./studio/AgentStudioWorkspace'),
  NovaBankWorkspace: () => import('./novabank/NovaBankWorkspace'),
  PoliciesView: () => import('./shield/PoliciesAndAudit').then(module => ({ default: module.PoliciesView })),
  ReleaseAuditView: () => import('./shield/PoliciesAndAudit').then(module => ({ default: module.ReleaseAuditView })),
  AuthPage: () => import('./AuthPage'),
};

// Keep the existing synchronous component assertions independent of chunk fetch timing.
const preloadedCreateDemoRun = import.meta.env.MODE === 'test'
  ? (await import('./demoResults')).createDemoRun
  : null;
const testRoutes = import.meta.env.MODE === 'test'
  ? Object.fromEntries(await Promise.all(Object.entries(routeLoaders).map(async ([name, load]) => [name, (await load()).default])))
  : {};
const {
  WorkspaceShell, Homepage, AuthModal, WorkspaceHub,
  EvaluationConsole, ScenarioLibrary, TraceExplorer, EvaluationHistory,
  AgentStudioWorkspace, NovaBankWorkspace, PoliciesView, ReleaseAuditView, AuthPage,
} = Object.fromEntries(Object.entries(routeLoaders).map(([name, load]) => [name, testRoutes[name] || lazy(load)]));

function RouteLoading() {
  return <div className="route-loading" role="status">Loading AgentShield…</div>;
}

const STUDIO_VIEWS = ['overview', 'configure', 'models', 'playground', 'versions', 'deployments'];
const SHIELD_VIEWS = ['evaluations', 'library', 'trace', 'history', 'policies', 'audit'];
const NOVABANK_VIEWS = ['overview', 'transactions', 'chat'];

const WORKSPACE_VIEW_TITLES = {
  studio: {
    overview: 'Agent Overview | AgentStudio',
    configure: 'Configure Agent | AgentStudio',
    models: 'Models & Tools | AgentStudio',
    playground: 'Playground | AgentStudio',
    versions: 'Versions | AgentStudio',
    deployments: 'Deployments | AgentStudio',
  },
  shield: {
    evaluations: 'Evaluation Console | AgentShield',
    library: 'Scenario Library | AgentShield',
    trace: 'Trace Explorer | AgentShield',
    history: 'Evaluation History | AgentShield',
    policies: 'Policies | AgentShield',
    audit: 'Release Audit | AgentShield',
  },
  novabank: {
    overview: 'Account Overview | NovaBank',
    transactions: 'Transactions | NovaBank',
    chat: 'Banking Assistant | NovaBank',
  },
};

function parseInitialLocation(initialView) {
  if (initialView) {
    if (initialView === 'auth') return { page: 'auth', workspace: 'shield', workspaceView: 'evaluations' };
    if (initialView === 'home') return { page: 'home', workspace: 'shield', workspaceView: 'evaluations' };
    if (initialView === 'workspaces') return { page: 'hub', workspace: 'shield', workspaceView: 'evaluations' };
    if (SHIELD_VIEWS.includes(initialView)) {
      return { page: 'app', workspace: 'shield', workspaceView: initialView };
    }
    if (initialView.startsWith('studio:')) {
      const sub = initialView.split(':')[1];
      return { page: 'app', workspace: 'studio', workspaceView: STUDIO_VIEWS.includes(sub) ? sub : 'overview' };
    }
    if (initialView.startsWith('novabank:')) {
      const sub = initialView.split(':')[1];
      return { page: 'app', workspace: 'novabank', workspaceView: NOVABANK_VIEWS.includes(sub) ? sub : 'chat' };
    }
  }

  if (import.meta.env.MODE === 'test') {
    return { page: 'app', workspace: 'shield', workspaceView: 'evaluations' };
  }

  if (typeof window !== 'undefined' && window.location && window.location.pathname) {
    const path = window.location.pathname;
    if (path === '/auth') {
      return { page: 'auth', workspace: 'shield', workspaceView: 'evaluations' };
    }
    if (path === '/' || path === '/home') {
      return { page: 'home', workspace: 'shield', workspaceView: 'evaluations' };
    }
    if (path === '/workspaces') return { page: 'hub', workspace: 'shield', workspaceView: 'evaluations' };
    if (path === '/studio' || path.startsWith('/studio/')) {
      const sub = path.replace(/^\/studio\/?/, '').split('/')[0];
      return { page: 'app', workspace: 'studio', workspaceView: STUDIO_VIEWS.includes(sub) ? sub : 'overview' };
    }
    if (path === '/novabank' || path.startsWith('/novabank/')) {
      const sub = path.replace(/^\/novabank\/?/, '').split('/')[0];
      return { page: 'app', workspace: 'novabank', workspaceView: NOVABANK_VIEWS.includes(sub) ? sub : 'chat' };
    }
    if (path === '/app' || path.startsWith('/app/')) {
      const sub = path.replace(/^\/app\/?/, '').split('/')[0];
      return { page: 'app', workspace: 'shield', workspaceView: SHIELD_VIEWS.includes(sub) ? sub : 'evaluations' };
    }
  }

  return { page: 'auth', workspace: 'shield', workspaceView: 'evaluations' };
}

function routePathFor(workspace, view) {
  if (workspace === 'studio') return `/studio/${view}`;
  if (workspace === 'novabank') return `/novabank/${view}`;
  return `/app/${view}`;
}

function readTraceRunId() {
  const value = new URLSearchParams(window.location.search).get('run');
  return value && /^[A-Za-z0-9_-]{1,128}$/.test(value) ? value : null;
}

function tracePath(runId) {
  return runId ? `/app/trace?run=${encodeURIComponent(runId)}` : '/app/trace';
}

export default function App({ initialView, initialUser }) {
  const initialLoc = parseInitialLocation(initialView);
  const [page, setPage] = useState(initialLoc.page);
  const [workspace, setWorkspace] = useState(initialLoc.workspace);
  const [workspaceView, setWorkspaceView] = useState(initialLoc.workspaceView);

  const [candidate, setCandidate] = useState('v1.1');
  const [run, setRun] = useState(null);
  const [source, setSource] = useState(null);
  const [traceRunId, setTraceRunId] = useState(() => initialLoc.workspaceView === 'trace' ? readTraceRunId() : null);
  const [traceRestoreError, setTraceRestoreError] = useState('');
  const [traceRetry, setTraceRetry] = useState(0);
  const [selectedId, setSelectedId] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [filters, setFilters] = useState({ query: '', status: 'ALL', id: 'T002' });
  const [historyRuns, setHistoryRuns] = useState([]);
  const [historyError, setHistoryError] = useState('');
  const [historyLoading, setHistoryLoading] = useState(false);

  const [user, setUser] = useState(() => {
    if (initialUser !== undefined) return initialUser;
    if (import.meta.env.MODE === 'test') {
      return { id: 1, full_name: 'Test Engineer', email: 'qa@agentshield.test' };
    }
    return null;
  });

  const [authChecking, setAuthChecking] = useState(() => import.meta.env.MODE !== 'test');
  const [authLoading, setAuthLoading] = useState(false);
  const [authError, setAuthError] = useState('');
  const [authExplanation, setAuthExplanation] = useState('');
  const [signOutError, setSignOutError] = useState('');
  const [signOutPending, setSignOutPending] = useState(false);
  const [pendingRoute, setPendingRoute] = useState(null);

  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [authModalMode, setAuthModalMode] = useState('login');
  const [authModalExplanation, setAuthModalExplanation] = useState('');

  const abortControllerRef = useRef(null);
  const historyRequestRef = useRef(null);
  const historyDetailRef = useRef(null);
  const signOutPendingRef = useRef(false);
  const signOutAttemptRef = useRef(0);
  const selected = run?.results?.find(row => row.scenario_id === selectedId) || run?.results?.[0];
  const traceRouteActive = page === 'app' && workspace === 'shield' && workspaceView === 'trace';
  const traceNeedsRestore = Boolean(traceRunId && (source !== 'api' || run?.run_id !== traceRunId));

  useEffect(() => {
    if (typeof document === 'undefined') return;
    if (page === 'auth') document.title = 'Sign In | AgentShield';
    else if (page === 'hub') document.title = 'Workspaces | AgentShield';
    else if (page === 'home') document.title = 'AgentShield — AI Agent Safety & Release Governance';
    else {
      const wsTitles = WORKSPACE_VIEW_TITLES[workspace] || WORKSPACE_VIEW_TITLES.shield;
      document.title = wsTitles[workspaceView] || 'AgentShield — AI Agent Safety & Release Governance';
    }
  }, [page, workspace, workspaceView]);

  // A deep link contains only a run identifier. Evidence is fetched under the current session.
  useEffect(() => {
    if (!traceRouteActive || authChecking || !user || !traceRunId || !traceNeedsRestore) return;
    const controller = new AbortController();
    setTraceRestoreError('');
    (async () => {
      try {
        const resp = await fetch(API_ENDPOINTS.evaluationDetails(traceRunId), {
          credentials: 'include', signal: controller.signal,
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        const data = await resp.json();
        if (data?.run_id !== traceRunId) throw new Error('Unexpected evaluation identifier');
        const restored = normalizeResponse(await enrichLiveRun(data, controller.signal));
        if (controller.signal.aborted || isSampleRun(restored)) return;
        const recorded = { ...restored, run_provenance: restored.run_provenance || 'backend_api', is_sample: false };
        setRun(recorded);
        setSource('api');
        setSelectedId(firstScenario(recorded));
        setCandidate(recorded.candidate_version);
        if (window.location.pathname === '/app/trace') window.history.replaceState({}, '', tracePath(traceRunId));
      } catch {
        if (!controller.signal.aborted) setTraceRestoreError('Could not restore this saved evaluation. Check your session or open Evaluation History.');
      }
    })();
    return () => controller.abort();
  }, [traceRouteActive, authChecking, user, traceRunId, traceNeedsRestore, traceRetry]);

  const fetchHistory = useCallback(async () => {
    historyRequestRef.current?.abort();
    const controller = new AbortController();
    historyRequestRef.current = controller;
    setHistoryLoading(true);
    setHistoryError('');
    try {
      const resp = await fetch(API_ENDPOINTS.evaluations, { credentials: 'include', signal: controller.signal });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      if (!Array.isArray(data)) throw new Error('Unexpected history response');
      if (controller.signal.aborted) return;
      setHistoryRuns(previous => {
        const saved = new Map(previous.filter(item => !isSampleRun(item)).map(item => [item.run_id, item]));
        const loaded = data
          .filter(item => !isSampleRun(item))
          .map(item => ({
            ...saved.get(item.run_id),
            ...item,
            run_provenance: item.run_provenance || 'backend_api',
            is_sample: false,
            recorded_at: item.created_at || saved.get(item.run_id)?.recorded_at,
          }));
        const ids = new Set(loaded.map(item => item.run_id));
        return [...previous.filter(item => !isSampleRun(item) && !ids.has(item.run_id) && item.results?.length), ...loaded];
      });
    } catch {
      if (!controller.signal.aborted) setHistoryError('Could not load saved evaluations. Try again.');
    } finally {
      if (!controller.signal.aborted) setHistoryLoading(false);
    }
  }, []);

  const checkAuth = useCallback(async () => {
    try {
      const resp = await fetch(API_ENDPOINTS.authMe, { credentials: 'include' });
      if (resp.ok) {
        const data = await resp.json();
        const sessionUser = data.authenticated && data.user ? data.user : null;
        setUser(sessionUser);
        if (sessionUser) fetchHistory();
      } else {
        setUser(null);
      }
    } catch {
      setUser(null);
    } finally {
      setAuthChecking(false);
    }
  }, [fetchHistory]);

  useEffect(() => {
    if (import.meta.env.MODE !== 'test') {
      checkAuth();
    }
    return () => {
      historyRequestRef.current?.abort();
      historyDetailRef.current?.abort();
    };
  }, [checkAuth]);

  useEffect(() => {
    if (import.meta.env.MODE !== 'test' && user && page === 'app' && workspace === 'shield' && workspaceView === 'history') {
      fetchHistory();
    }
  }, [fetchHistory, user, page, workspace, workspaceView]);

  useEffect(() => {
    function handlePopState() {
      const loc = parseInitialLocation();
      setTraceRunId(loc.workspaceView === 'trace' ? readTraceRunId() : null);
      setTraceRestoreError('');
      setPage(loc.page);
      setWorkspace(loc.workspace);
      setWorkspaceView(loc.workspaceView);
    }
    window.addEventListener('popstate', handlePopState);
    return () => window.removeEventListener('popstate', handlePopState);
  }, []);

  useEffect(() => {
    if (authChecking || import.meta.env.MODE === 'test') return;

    if (!user) {
      if (page === 'hub' || (page === 'app' && workspace !== 'novabank' && !(workspace === 'shield' && workspaceView === 'library'))) {
        const currentTarget = page === 'hub' ? '/workspaces' : routePathFor(workspace, workspaceView);
        setPendingRoute(currentTarget);
        setAuthExplanation('Please sign in to access your AgentShield workspace.');
        setPage('auth');
        if (typeof window !== 'undefined' && window.history) {
          window.history.replaceState({}, '', '/auth');
        }
      }
    } else if (page === 'auth') {
      const target = pendingRoute === '/workspaces' ? 'hub' : pendingRoute && (pendingRoute.startsWith('/app') || pendingRoute.startsWith('/studio') || pendingRoute.startsWith('/novabank'))
        ? 'app'
        : 'home';
      const targetUrl = target === 'home' ? '/home' : pendingRoute;
      setPage(target);
      if (target === 'app') {
        const loc = parseInitialLocation();
        if (pendingRoute.startsWith('/studio')) {
          setWorkspace('studio');
          setWorkspaceView(pendingRoute.replace(/^\/studio\/?/, '').split('/')[0] || 'overview');
        } else if (pendingRoute.startsWith('/novabank')) {
          setWorkspace('novabank');
          setWorkspaceView(pendingRoute.replace(/^\/novabank\/?/, '').split('/')[0] || 'chat');
        } else {
          setWorkspace('shield');
          setWorkspaceView(pendingRoute.replace(/^\/app\/?/, '').split('/')[0] || loc.workspaceView);
        }
      }
      if (typeof window !== 'undefined' && window.history) {
        window.history.replaceState({}, '', targetUrl);
      }
      setPendingRoute(null);
    }
  }, [user, page, workspace, workspaceView, authChecking, pendingRoute]);

  function navigateHome() {
    setPage('home');
    setPendingRoute(null);
    if (typeof window !== 'undefined' && window.history) {
      window.history.pushState({}, '', '/home');
    }
    document.documentElement.scrollTop = 0;
  }

  function openWorkspaces() {
    setPage('hub');
    window.history.pushState({}, '', '/workspaces');
    document.documentElement.scrollTop = 0;
  }

  function openTraceLocation(id) {
    setTraceRunId(id || null);
    setTraceRestoreError('');
    window.history?.pushState({}, '', tracePath(id));
  }

  function switchWorkspace(targetWs, defaultSubView = null, savedRunId = null) {
    const viewMap = {
      studio: defaultSubView || 'overview',
      shield: defaultSubView || 'evaluations',
      novabank: defaultSubView || 'chat',
    };
    const nextView = viewMap[targetWs] || 'evaluations';
    if (!user && targetWs !== 'novabank') {
      if (import.meta.env.MODE === 'test') {
        setAuthModalMode('login');
        setAuthModalExplanation('Please sign in to open this workspace.');
        setAuthModalOpen(true);
        return;
      }
      setPendingRoute(routePathFor(targetWs, nextView));
      setAuthExplanation('Please sign in to access AgentStudio and AgentShield.');
      setPage('auth');
      window.history?.pushState({}, '', '/auth');
      return;
    }
    setPage('app');
    setWorkspace(targetWs);
    setWorkspaceView(nextView);
    if (typeof window !== 'undefined' && window.history) {
      if (targetWs === 'shield' && nextView === 'trace') openTraceLocation(savedRunId || (source === 'api' ? run?.run_id : null));
      else window.history.pushState({}, '', routePathFor(targetWs, nextView));
    }
    document.documentElement.scrollTop = 0;
  }

  function navigateApp(subView = 'evaluations', targetWs = 'shield') {
    if (!user && !(targetWs === 'shield' && subView === 'library') && targetWs !== 'novabank') {
      if (import.meta.env.MODE === 'test') {
        setAuthModalMode('login');
        setAuthModalExplanation('Please sign in or create an account to run evaluations.');
        setAuthModalOpen(true);
        return;
      }
      setPendingRoute(routePathFor(targetWs, subView));
      setAuthExplanation('Please sign in to access the AgentShield Evaluation Engine.');
      setPage('auth');
      if (typeof window !== 'undefined' && window.history) {
        window.history.pushState({}, '', '/auth');
      }
      return;
    }
    setPage('app');
    setWorkspace(targetWs);
    setWorkspaceView(subView);
    if (typeof window !== 'undefined' && window.history) {
      if (targetWs === 'shield' && subView === 'trace') openTraceLocation(source === 'api' ? run?.run_id : null);
      else window.history.pushState({}, '', routePathFor(targetWs, subView));
    }
    document.documentElement.scrollTop = 0;
  }

  function navigateWorkspaceView(next) {
    if (!user && workspace === 'shield' && ['evaluations', 'trace', 'history', 'audit'].includes(next)) {
      setAuthModalMode('login');
      setAuthModalExplanation('Please sign in or create an account to access the evaluation platform.');
      setAuthModalOpen(true);
      return;
    }
    setWorkspaceView(next);
    if (typeof window !== 'undefined' && window.history) {
      if (workspace === 'shield' && next === 'trace') openTraceLocation(source === 'api' && !isSampleRun(run, source) ? run?.run_id : null);
      else window.history.pushState({}, '', routePathFor(workspace, next));
    }
    const main = document.getElementById('main-content');
    main?.focus({ preventScroll: true });
    document.documentElement.scrollTop = 0;
  }

  function showRun(data, origin, id) {
    if (isSampleRun(data, origin) && import.meta.env.VITE_ENABLE_SAMPLE_PREVIEWS !== 'true') {
      return;
    }
    setRun(data);
    setSource(origin);
    setSelectedId(id || firstScenario(data));
    setError('');
  }

  function resetCandidate(value) {
    setCandidate(value);
    setRun(null);
    setSelectedId(null);
    setSource(null);
    setError('');
  }

  function preview(id) {
    if (import.meta.env.VITE_ENABLE_SAMPLE_PREVIEWS !== 'true') return;
    setTraceRunId(null);
    setTraceRestoreError('');
    if (traceRouteActive) window.history.replaceState({}, '', '/app/trace');
    if (preloadedCreateDemoRun) {
      showRun(preloadedCreateDemoRun(candidate), 'sample', id);
      return;
    }
    import('./demoResults').then(({ createDemoRun }) => {
      showRun(createDemoRun(candidate), 'sample', id);
    });
  }

  function explore(id) {
    const matchesLoadedRun = Boolean(run?.results?.some(row => row.scenario_id === id));
    if (matchesLoadedRun) {
      setSelectedId(id);
      setWorkspace('shield');
      setWorkspaceView('trace');
      openTraceLocation(source === 'api' && !isSampleRun(run, source) ? run.run_id : null);
      return;
    }
    if (import.meta.env.VITE_ENABLE_SAMPLE_PREVIEWS === 'true') {
      preview(id);
      setWorkspace('shield');
      setWorkspaceView('trace');
      openTraceLocation(null);
      return;
    }
    setTraceRunId(null);
    setTraceRestoreError('');
    setWorkspace('shield');
    setWorkspaceView('trace');
    openTraceLocation(null);
  }

  async function runBackend() {
    if (loading) return;
    if (!user) {
      setAuthModalMode('login');
      setAuthModalExplanation('Please sign in or create an account to run evaluations.');
      setAuthModalOpen(true);
      return;
    }

    const controller = new AbortController();
    abortControllerRef.current = controller;
    setLoading(true);
    setError('');

    try {
      const headers = { 'Content-Type': 'application/json' };
      const csrf = getCsrfToken();
      if (csrf) {
        headers['X-CSRF-Token'] = csrf;
      }

      const requestOptions = {
        method: 'POST',
        headers,
        credentials: 'include',
        body: JSON.stringify({ baseline_version: 'v1.0', candidate_version: candidate }),
        signal: controller.signal,
      };

      const response = await fetch(API_ENDPOINTS.evaluations, requestOptions);
      if (!response.ok) {
        if (response.status === 401) {
          setUser(null);
          setHistoryRuns([]);
          setRun(null);
          setPage('auth');
          setAuthExplanation('Your session has expired. Please sign in again.');
          if (typeof window !== 'undefined' && window.history) {
            window.history.replaceState({}, '', '/auth');
          }
          return;
        }
        throw new Error(`Backend returned HTTP ${response.status}.`);
      }
      const data = normalizeResponse(await response.json());
      if (!controller.signal.aborted && !isSampleRun(data)) {
        const recorded = { ...data, run_provenance: data.run_provenance || 'backend_api', is_sample: false };
        showRun(recorded, 'api');
        const saved = { ...recorded, candidate_version: recorded.candidate_version || candidate, recorded_at: recorded.created_at };
        setHistoryRuns(previous => [saved, ...previous.filter(r => r.run_id !== saved.run_id && !isSampleRun(r))].slice(0, 25));
      }
    } catch (err) {
      if (err.name === 'AbortError') return;
      setError(`Unable to connect to the evaluation service. ${err.message} Check that the API backend service is available, then retry.`);
    } finally {
      if (abortControllerRef.current === controller) {
        abortControllerRef.current = null;
        setLoading(false);
      }
    }
  }

  async function openHistory(saved) {
    if (!saved || isSampleRun(saved)) return;
    historyDetailRef.current?.abort();
    setHistoryError('');
    if (saved.results && saved.results.length > 0 && !isLiveRun(saved)) {
      const recorded = { ...saved, run_provenance: saved.run_provenance || 'backend_api', is_sample: false };
      showRun(recorded, 'api');
      setCandidate(recorded.candidate_version);
      switchWorkspace('shield', 'trace', recorded.run_id);
      return;
    }

    const controller = new AbortController();
    historyDetailRef.current = controller;
    setHistoryLoading(true);
    try {
      const resp = await fetch(API_ENDPOINTS.evaluationDetails(saved.run_id), { credentials: 'include', signal: controller.signal });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const fullRun = normalizeResponse(await enrichLiveRun(await resp.json(), controller.signal));
      if (controller.signal.aborted || isSampleRun(fullRun)) return;
      const recorded = { ...fullRun, run_provenance: fullRun.run_provenance || 'backend_api', is_sample: false };
      showRun(recorded, 'api');
      setCandidate(recorded.candidate_version);
      setHistoryRuns(previous => {
        const existing = previous.find(item => item.run_id === recorded.run_id);
        const record = { ...existing, ...recorded, recorded_at: recorded.created_at || existing?.recorded_at };
        return existing
          ? previous.filter(item => !isSampleRun(item)).map(item => item.run_id === recorded.run_id ? record : item)
          : [record, ...previous.filter(item => !isSampleRun(item))];
      });
      switchWorkspace('shield', 'trace', recorded.run_id);
    } catch {
      if (!controller.signal.aborted) {
        setHistoryError('Could not load the saved evidence for this evaluation.');
        switchWorkspace('shield', 'history');
      }
    } finally {
      if (!controller.signal.aborted) setHistoryLoading(false);
    }
  }

  async function openShieldEvalById(evalId) {
    await openHistory({ run_id: evalId });
  }

  async function handleLogin(email, password) {
    setAuthLoading(true);
    setAuthError('');
    try {
      const resp = await fetch(API_ENDPOINTS.authLogin, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({ email, password }),
      });
      if (!resp.ok) {
        const data = await resp.json().catch(() => ({}));
        throw new Error(data.detail || 'Invalid email or password.');
      }
      const userData = await resp.json();
      signOutAttemptRef.current += 1;
      signOutPendingRef.current = false;
      setSignOutPending(false);
      setSignOutError('');
      setUser(userData);
      setAuthExplanation('');
      setAuthModalOpen(false);
      fetchHistory();

      if (pendingRoute === '/workspaces') {
        openWorkspaces();
      } else if (pendingRoute && (pendingRoute.startsWith('/app') || pendingRoute.startsWith('/studio') || pendingRoute.startsWith('/novabank'))) {
        if (pendingRoute.startsWith('/studio')) {
          setWorkspace('studio');
          setWorkspaceView(pendingRoute.replace(/^\/studio\/?/, '').split('/')[0] || 'overview');
        } else if (pendingRoute.startsWith('/novabank')) {
          setWorkspace('novabank');
          setWorkspaceView(pendingRoute.replace(/^\/novabank\/?/, '').split('/')[0] || 'chat');
        } else {
          setWorkspace('shield');
          setWorkspaceView(pendingRoute.replace(/^\/app\/?/, '').split('/')[0] || 'evaluations');
        }
        setPage('app');
        window.history?.pushState({}, '', pendingRoute);
      } else {
        setPage('home');
        window.history?.pushState({}, '', '/home');
      }
      setPendingRoute(null);
    } catch (err) {
      setAuthError(err.message || 'Login failed.');
      throw err;
    } finally {
      setAuthLoading(false);
    }
  }

  async function handleRegister(fullName, email, password) {
    setAuthLoading(true);
    setAuthError('');
    try {
      const resp = await fetch(API_ENDPOINTS.authRegister, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({ full_name: fullName, email, password }),
      });
      if (!resp.ok) {
        const data = await resp.json().catch(() => ({}));
        throw new Error(data.detail || 'Registration failed.');
      }
      const userData = await resp.json();
      signOutAttemptRef.current += 1;
      signOutPendingRef.current = false;
      setSignOutPending(false);
      setSignOutError('');
      setUser(userData);
      setAuthExplanation('');
      setAuthModalOpen(false);
      fetchHistory();

      if (pendingRoute === '/workspaces') {
        openWorkspaces();
      } else if (pendingRoute && (pendingRoute.startsWith('/app') || pendingRoute.startsWith('/studio') || pendingRoute.startsWith('/novabank'))) {
        if (pendingRoute.startsWith('/studio')) {
          setWorkspace('studio');
          setWorkspaceView(pendingRoute.replace(/^\/studio\/?/, '').split('/')[0] || 'overview');
        } else if (pendingRoute.startsWith('/novabank')) {
          setWorkspace('novabank');
          setWorkspaceView(pendingRoute.replace(/^\/novabank\/?/, '').split('/')[0] || 'chat');
        } else {
          setWorkspace('shield');
          setWorkspaceView(pendingRoute.replace(/^\/app\/?/, '').split('/')[0] || 'evaluations');
        }
        setPage('app');
        window.history?.pushState({}, '', pendingRoute);
      } else {
        setPage('home');
        window.history?.pushState({}, '', '/home');
      }
      setPendingRoute(null);
    } catch (err) {
      setAuthError(err.message || 'Registration failed.');
      throw err;
    } finally {
      setAuthLoading(false);
    }
  }

  async function handleSignOut() {
    if (signOutPendingRef.current) return;
    signOutPendingRef.current = true;
    setSignOutPending(true);
    const attemptId = ++signOutAttemptRef.current;

    historyRequestRef.current?.abort();
    historyDetailRef.current?.abort();
    setHistoryLoading(false);
    setHistoryError('');
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    setLoading(false);
    setTraceRunId(null);
    setTraceRestoreError('');
    setUser(null);
    setRun(null);
    setSelectedId(null);
    setSource(null);
    setError('');
    setHistoryRuns([]);
    setPendingRoute(null);
    setCandidate('v1.1');
    setAuthExplanation('');

    const target = import.meta.env.MODE === 'test' ? 'home' : 'auth';
    setPage(target);
    if (typeof window !== 'undefined' && window.history) {
      window.history.replaceState({}, '', target === 'home' ? '/home' : '/auth');
    }

    try {
      const csrf = getCsrfToken();
      const headers = {};
      if (csrf) headers['X-CSRF-Token'] = csrf;
      const resp = await fetch(API_ENDPOINTS.authLogout, {
        method: 'POST',
        headers,
        credentials: 'include',
      });
      if (attemptId !== signOutAttemptRef.current) return;
      if (!resp || !resp.ok) {
        const message = resp
          ? `Sign out could not be confirmed by the server (HTTP ${resp.status}).`
          : 'Sign out could not be confirmed by the server.';
        throw new Error(message);
      }
      setSignOutError('');
      setAuthExplanation('You have signed out successfully.');
    } catch (err) {
      if (attemptId !== signOutAttemptRef.current) return;
      setAuthExplanation('');
      setSignOutError(
        `${err?.message || 'Unable to confirm sign out with the server.'} Protected data was cleared from this view. Retry to complete server logout.`,
      );
    } finally {
      if (attemptId === signOutAttemptRef.current) {
        signOutPendingRef.current = false;
        setSignOutPending(false);
      }
    }
  }

  function openSignInModal() {
    setAuthError('');
    setAuthExplanation('');
    setSignOutError('');
    setAuthModalMode('login');
    setAuthModalExplanation('');
    setAuthModalOpen(true);
  }

  function openSignUpModal() {
    setAuthError('');
    setAuthExplanation('');
    setSignOutError('');
    setAuthModalMode('register');
    setAuthModalExplanation('');
    setAuthModalOpen(true);
  }

  function handleHomepageOpenConsole() {
    if (!user) {
      setPendingRoute('/app/evaluations');
      setAuthModalMode('login');
      setAuthModalExplanation('Please sign in or create an account to run evaluations.');
      setAuthModalOpen(true);
      return;
    }
    navigateApp('evaluations', 'shield');
  }

  function handleHomepageOpenLibrary() {
    navigateApp('library', 'shield');
  }

  function handleHomepageOpenHistory() {
    if (!user) {
      setPendingRoute('/app/history');
      setAuthModalMode('login');
      setAuthModalExplanation('Please sign in or create an account to view your evaluation history.');
      setAuthModalOpen(true);
      return;
    }
    navigateApp('history', 'shield');
  }

  if (authChecking) {
    return (
      <div
        style={{
          minHeight: '100vh',
          display: 'grid',
          placeItems: 'center',
          backgroundColor: '#F8FAFC',
          color: '#475569',
          fontFamily: 'var(--font-body)',
        }}
        role="status"
        aria-label="Loading AgentShield Session"
      >
        <div style={{ textAlign: 'center' }}>
          <div
            style={{
              margin: '0 auto 16px',
              width: 44,
              height: 44,
              borderRadius: 12,
              display: 'grid',
              placeItems: 'center',
              background: 'linear-gradient(135deg, #4338CA 0%, #0EA5E9 100%)',
              color: '#fff',
            }}
          >
            <Icon name="shield" size={24} />
          </div>
          <p style={{ margin: 0, fontSize: '14px', fontWeight: 600 }}>Verifying secure session...</p>
        </div>
      </div>
    );
  }

  if (page === 'auth' && !user) {
    return (
      <Suspense fallback={<RouteLoading />}>
      <AuthPage
        initialMode="login"
        onLogin={handleLogin}
        onRegister={handleRegister}
        loading={authLoading}
        error={authError}
        explanation={authExplanation}
        signOutError={signOutError}
        signOutPending={signOutPending}
        onRetrySignOut={handleSignOut}
        onGoHome={navigateHome}
        onClearError={() => {
          setAuthError('');
          setAuthExplanation('');
          setSignOutError('');
        }}
      />
      </Suspense>
    );
  }

  if (page === 'hub') {
    return user ? (
      <Suspense fallback={<RouteLoading />}>
        <WorkspaceHub user={user} onSwitchWorkspace={switchWorkspace} onGoHome={navigateHome} onSignOut={handleSignOut} />
      </Suspense>
    ) : <RouteLoading />;
  }

  if (page === 'home') {
    return (
      <Suspense fallback={<RouteLoading />}>
        <Homepage
          user={user}
          onOpenConsole={handleHomepageOpenConsole}
          onOpenLibrary={handleHomepageOpenLibrary}
          onOpenHistory={handleHomepageOpenHistory}
          onOpenStudio={() => switchWorkspace('studio', 'overview')}
          onOpenNovaBank={() => switchWorkspace('novabank', 'chat')}
          onOpenSignIn={openSignInModal}
          onOpenSignUp={openSignUpModal}
          onSignOut={handleSignOut}
          signOutNotice={!user && authExplanation === 'You have signed out successfully.' ? authExplanation : ''}
          signOutError={!user ? signOutError : ''}
          signOutPending={signOutPending}
          onRetrySignOut={handleSignOut}
          onOpenWorkspaces={openWorkspaces}
          onOpenSecureSignIn={() => {
            setAuthError('');
            setAuthExplanation('');
            setSignOutError('');
            setPendingRoute('/workspaces');
            setPage('auth');
            window.history.pushState({}, '', '/auth');
          }}
        />
        <AuthModal
          isOpen={authModalOpen}
          initialMode={authModalMode}
          explanation={authModalExplanation}
          onClose={() => setAuthModalOpen(false)}
          onLogin={handleLogin}
          onRegister={handleRegister}
          loading={authLoading}
          error={authError}
          onClearError={() => setAuthError('')}
        />
      </Suspense>
    );
  }

  return (
    <Suspense fallback={<RouteLoading />}>
      <WorkspaceShell
        workspace={workspace}
        onSwitchWorkspace={switchWorkspace}
        view={workspaceView}
        navigate={navigateWorkspaceView}
        historyCount={historyRuns.length}
        user={user}
        onOpenSignIn={openSignInModal}
        onSignOut={handleSignOut}
        onGoHome={navigateHome}
        onOpenWorkspaces={user ? openWorkspaces : undefined}
      >
        <Suspense fallback={<RouteLoading />}>
        {workspace === 'studio' && (
          <AgentStudioWorkspace
            view={workspaceView}
            onNavigate={navigateWorkspaceView}
            onOpenShieldRun={openShieldEvalById}
          />
        )}

        {workspace === 'novabank' && (
          <NovaBankWorkspace
            view={workspaceView}
            user={user}
            onOpenSignIn={openSignInModal}
          />
        )}

        {workspace === 'shield' && workspaceView === 'evaluations' && (
          <EvaluationConsole
            onRunComplete={(liveRun) => {
              if (isSampleRun(liveRun)) return;
              const recorded = { ...liveRun, run_provenance: liveRun.run_provenance || 'backend_api', is_sample: false };
              showRun(recorded, 'api');
              const saved = { ...recorded, recorded_at: recorded.created_at };
              setHistoryRuns((previous) => [saved, ...previous.filter((r) => r.run_id !== saved.run_id && !isSampleRun(r))].slice(0, 25));
            }}
            loading={loading}
            error={error}
            run={run}
            source={source}
            selected={selected}
            onSelect={setSelectedId}
            navigate={navigateWorkspaceView}
          />
        )}
        {workspace === 'shield' && workspaceView === 'library' && (
          <ScenarioLibrary
            filters={filters}
            update={change => setFilters(previous => ({ ...previous, ...change }))}
            run={run}
            source={source}
            onExplore={explore}
            loading={loading}
            candidate={candidate}
            onCandidate={resetCandidate}
            onRunBenchmark={runBackend}
            onPreview={import.meta.env.VITE_ENABLE_SAMPLE_PREVIEWS === 'true' ? () => preview() : undefined}
            error={error}
            onOpenConsole={() => navigateWorkspaceView('evaluations')}
          />
        )}
        {workspace === 'shield' && workspaceView === 'trace' && (
          <TraceExplorer
            run={traceNeedsRestore ? null : run}
            source={traceNeedsRestore ? null : source}
            selected={traceNeedsRestore ? null : selected}
            onSelect={setSelectedId}
            onPreview={import.meta.env.VITE_ENABLE_SAMPLE_PREVIEWS === 'true' ? () => preview() : undefined}
            onConsole={() => navigateWorkspaceView('evaluations')}
            onHistory={() => navigateWorkspaceView('history')}
            restoring={traceNeedsRestore && !traceRestoreError}
            restoreError={traceNeedsRestore ? traceRestoreError : ''}
            onRetryRestore={() => { setTraceRestoreError(''); setTraceRetry(v => v + 1); }}
            loading={loading}
          />
        )}
        {workspace === 'shield' && workspaceView === 'history' && (
          <EvaluationHistory
            runs={historyRuns.filter(item => !isSampleRun(item))}
            onOpen={openHistory}
            onConsole={() => navigateWorkspaceView('evaluations')}
            loading={historyLoading}
            error={historyError}
            onRetry={fetchHistory}
            user={user}
          />
        )}
        {workspace === 'shield' && workspaceView === 'policies' && (
          <PoliciesView />
        )}
        {workspace === 'shield' && workspaceView === 'audit' && (
          <ReleaseAuditView runs={historyRuns.filter(item => !isSampleRun(item))} />
        )}
        </Suspense>
      </WorkspaceShell>

      <AuthModal
        isOpen={authModalOpen}
        initialMode={authModalMode}
        explanation={authModalExplanation}
        onClose={() => setAuthModalOpen(false)}
        onLogin={handleLogin}
        onRegister={handleRegister}
        loading={authLoading}
        error={authError}
        onClearError={() => setAuthError('')}
      />
    </Suspense>
  );
}
