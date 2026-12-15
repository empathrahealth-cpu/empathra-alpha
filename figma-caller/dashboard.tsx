import { useState, type ReactNode } from 'react';
import { createRoot } from 'react-dom/client';
import {
  Activity, AlertCircle, Bell, Calendar, ChevronLeft, ChevronRight, ClipboardList, Clock,
  FileText, LayoutDashboard, Phone, RefreshCw, Search, Settings, Smartphone, Users, Wallet,
} from 'lucide-react';
import { HealthcareKPICard } from './HealthcareKPICard';
import './style.css';

type Action = { label: string; path: string; call?: string };
type Item = {
  title: string; detail: string; status: string; actions: Action[]; payment?: string;
  time?: string; state?: string; provider?: string; slot?: string;
};
type Provider = { id: string; name: string; specialties: string; payment: string };
type Model = {
  view: string; practice: string; today: string; month: string;
  calls: number; booked: number; review: number; attention: number;
  callActivity: Item[]; requests: Item[]; appointments: Item[]; providers: Provider[];
  practiceAccess: boolean; canSignIn: boolean; handoffEnabled: boolean;
  confirmationEnabled: boolean; nexHealthEnabled: boolean;
};

const nav = [
  { view: 'dashboard', label: 'Dashboard', path: '/queue', icon: LayoutDashboard },
  { view: 'calls', label: 'Live Calls', path: '/live-calls', icon: Phone },
  { view: 'schedule', label: 'Scheduling', path: '/scheduling', icon: Calendar },
  { view: 'providers', label: 'Providers', path: '/providers', icon: Users },
  { view: 'forms', label: 'Intake Forms', path: '/forms', icon: FileText },
  { view: 'settings', label: 'Settings', path: '/settings', icon: Settings },
  { view: 'mobile', label: 'Provider Mobile', path: '/provider-mobile', icon: Smartphone },
  { view: 'remittance', label: 'Remittance', path: '/remittance', icon: Wallet },
  { view: 'scenarios', label: 'Call scenarios', path: '/', icon: ClipboardList },
];

const actionStyle = 'inline-flex min-h-10 items-center justify-center gap-2 rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm font-medium text-gray-700 hover:border-blue-300 hover:text-blue-700';
const primaryStyle = 'inline-flex min-h-10 items-center justify-center gap-2 rounded-lg bg-[#1B3FBF] px-3 py-2 text-sm font-medium text-white hover:bg-blue-800';

function Actions({ actions }: { actions: Action[] }) {
  return <div className="flex flex-wrap gap-2">
    {actions.map(action => action.path.startsWith('/request/') && action.path.split('/').length === 3
      ? <a key={action.label} href={action.path} className={actionStyle}>{action.label}</a>
      : <form key={action.label} method="post" action={action.path}>
        {action.call && <input type="hidden" name="call_sid" value={action.call} />}
        <button className={action.label === 'Approve' ? primaryStyle : actionStyle}>{action.label}</button>
      </form>)}
  </div>;
}

function Panel({ title, subtitle, children, trailing, id }: {
  title: string; subtitle?: string; children: ReactNode; trailing?: ReactNode; id?: string;
}) {
  return <section id={id} className="min-w-0 rounded-2xl border border-gray-200 bg-white p-4 sm:p-6">
    <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
      <div><h2 className="text-lg font-semibold">{title}</h2>
        {subtitle && <p className="mt-1 text-sm text-gray-600">{subtitle}</p>}</div>
      {trailing}
    </div>
    {children}
  </section>;
}

function ActivityList({ items, empty }: { items: Item[]; empty: string }) {
  if (!items.length) return <p className="rounded-xl bg-gray-50 p-4 text-sm text-gray-600">{empty}</p>;
  return <ul className="space-y-3">
    {items.map((item, index) => <li key={index} className="space-y-3 rounded-xl border border-gray-200 p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0"><p className="font-semibold">{item.title}</p>
          {item.detail && <p className="mt-1 text-sm text-gray-600">{item.detail}</p>}
          {item.time && <time className="mt-1 block text-xs text-gray-500">{item.time}</time>}
          {item.payment && <p className="mt-1 text-sm font-medium text-green-800">{item.payment}</p>}</div>
        <span className="rounded-full bg-blue-50 px-2.5 py-1 text-xs font-medium text-blue-800">{item.status}</span>
      </div>
      {item.actions.length > 0 && <Actions actions={item.actions} />}
    </li>)}
  </ul>;
}

function CalendarView({ model }: { model: Model }) {
  const [selected, setSelected] = useState(model.today);
  const [month, setMonth] = useState(model.today.slice(0, 7) + '-01');
  const [provider, setProvider] = useState('');
  const start = new Date(month + 'T12:00:00');
  const end = new Date(start.getFullYear(), start.getMonth() + 1, 0).getDate();
  const matched = model.appointments.filter(item => !provider || item.provider === provider);
  const days = Array.from({ length: start.getDay() + end }, (_, index) => {
    const day = index - start.getDay() + 1;
    return day < 1 ? '' : month.slice(0, 8) + String(day).padStart(2, '0');
  });
  const move = (delta: number) => {
    const date = new Date(start.getFullYear(), start.getMonth() + delta, 1);
    const next = date.getFullYear() + '-' + String(date.getMonth() + 1).padStart(2, '0') + '-01';
    setMonth(next);
    setSelected(next);
  };
  const dateLabel = (day: string) => new Date(day + 'T12:00:00').toLocaleDateString('en-US',
    { weekday: 'long', month: 'long', day: 'numeric' });
  return <div className="grid gap-6 xl:grid-cols-2">
    <Panel title="Practice calendar" subtitle="Eastern time">
      <label className="mb-4 block text-sm font-medium">Counselor
        <select value={provider} onChange={event => setProvider(event.currentTarget.value)}
          className="ml-2 max-w-full rounded-lg border border-gray-200 bg-white p-2">
          <option value="">All counselors</option>
          {model.providers.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>
      </label>
      <div className="mb-4 flex items-center justify-between gap-1">
        <button type="button" className={actionStyle} onClick={() => move(-1)} aria-label="Previous month"><ChevronLeft size={18} /></button>
        <h3 className="font-semibold">{start.toLocaleDateString('en-US', { month: 'long', year: 'numeric' })}</h3>
        <button type="button" className={actionStyle} onClick={() => move(1)} aria-label="Next month"><ChevronRight size={18} /></button>
      </div>
      <div className="grid grid-cols-7 gap-1 text-center">
        {['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].map(day =>
          <span className="py-2 text-xs font-medium text-gray-600" key={day}>{day}</span>)}
        {days.map((day, index) => {
          if (!day) return <span key={'blank-' + index} />;
          const count = matched.filter(item => item.slot?.startsWith(day)).length;
          return <button type="button" key={day} aria-label={dateLabel(day) + ', ' + count + ' appointments'}
            aria-pressed={day === selected} aria-current={day === model.today ? 'date' : undefined}
            onClick={() => setSelected(day)}
            className={'flex min-h-11 flex-col items-center justify-center rounded-lg border text-sm ' +
              (day === selected ? 'border-blue-600 bg-blue-50 font-semibold text-blue-800' : 'border-gray-100 hover:bg-gray-50')}>
            {Number(day.slice(-2))}
            {count > 0 && <span className="text-xs font-semibold text-blue-700">{count} booked</span>}
          </button>;
        })}
      </div>
    </Panel>
    <div className="space-y-6">
      <Panel title={dateLabel(selected)}>
        <ActivityList items={matched.filter(item => item.slot?.startsWith(selected))} empty="No appointments on this date." />
      </Panel>
      <Panel title="Upcoming appointments">
        <ActivityList items={matched.filter(item => (item.slot ?? '') >= model.today).slice(0, 6)} empty="No upcoming appointments." />
      </Panel>
    </div>
  </div>;
}

function DashboardView({ model, requests, calls }: { model: Model; requests: Item[]; calls: Item[] }) {
  return <>
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <HealthcareKPICard title={'Emma calls · ' + model.month} value={String(model.calls)} icon={Phone} iconBgColor="bg-blue-50" iconColor="text-blue-600" />
      <HealthcareKPICard title="Appointments booked" value={String(model.booked)} icon={Calendar} iconBgColor="bg-green-50" iconColor="text-green-600" />
      <HealthcareKPICard title="Awaiting review" value={String(model.review)} icon={Clock} iconBgColor="bg-purple-50" iconColor="text-purple-600" />
      <HealthcareKPICard title="Needs attention" value={String(model.attention)} icon={AlertCircle} iconBgColor="bg-orange-50" iconColor="text-orange-600" />
    </div>
    <div className="grid gap-6 xl:grid-cols-2">
      <Panel title="Live Call Activity" subtitle="Recent requests and outcomes"
        trailing={<a href="/live-calls" className={actionStyle}>Open calls <ChevronRight size={15} /></a>}>
        <ActivityList items={calls.slice(0, 4)} empty="No Emma requests recorded yet." />
      </Panel>
      <Panel title="Schedule Overview" subtitle="Confirmed appointments"
        trailing={<a href="/scheduling" className={actionStyle}>View calendar <ChevronRight size={15} /></a>}>
        <ActivityList items={model.appointments.slice(0, 4)} empty="No appointments booked yet." />
      </Panel>
    </div>
    <Panel id="practice-queue" title="Practice Queue">
      <ActivityList items={requests} empty="No intake requests yet." />
    </Panel>
  </>;
}

function SettingsView({ model }: { model: Model }) {
  return <div className="grid gap-6 xl:grid-cols-2">
    <Panel title="Practice details">
      <dl className="grid grid-cols-2 gap-3 text-sm">
        <dt className="text-gray-600">Practice name</dt><dd>{model.practice}</dd>
        <dt className="text-gray-600">Scheduling time zone</dt><dd>Eastern</dd>
        <dt className="text-gray-600">Practice access</dt><dd>{model.practiceAccess ? 'Signed in' : 'Demo session'}</dd>
      </dl>
      {model.canSignIn && !model.practiceAccess && <form method="post" action="/practice-access" className="mt-5 space-y-3">
        <label className="block text-sm font-medium">Practice access key
          <input type="password" name="access_key" required autoComplete="current-password"
            className="mt-2 block w-full rounded-lg border border-gray-300 p-2.5" />
        </label>
        <button className={primaryStyle}>Connect practice access</button>
      </form>}
      {!model.canSignIn && <p className="mt-4 text-sm text-gray-600">Practice access for requests opened on another device is configured on the host.</p>}
    </Panel>
    <Panel title="Integration settings">
      <dl className="grid grid-cols-[1fr_auto] gap-3 text-sm">
        <dt>Emma intake link SMS</dt><dd>{model.handoffEnabled ? 'Enabled' : 'Off'}</dd>
        <dt>Booking confirmation SMS</dt><dd>{model.confirmationEnabled ? 'Enabled' : 'Off'}</dd>
        <dt>NexHealth sandbox</dt><dd>{model.nexHealthEnabled ? 'Enabled' : 'Off'}</dd>
      </dl>
    </Panel>
  </div>;
}

function Workspace({ model }: { model: Model }) {
  const [search, setSearch] = useState('');
  const [provider, setProvider] = useState(() => {
    const requested = new URLSearchParams(location.search).get('provider');
    return model.providers.find(item => item.id === requested)?.id ?? '';
  });
  const matches = (item: Item) => [item.title, item.detail, item.status].join(' ').toLowerCase().includes(search.trim().toLowerCase());
  const requests = model.requests.filter(matches);
  const calls = model.callActivity.filter(matches);
  const mobileRequests = requests.filter(item => item.state === 'review' && (!provider || item.provider === provider));
  const mobileBookings = model.appointments.filter(item => !provider || item.provider === provider);
  const titles: Record<string, string> = {
    dashboard: 'Operational Dashboard', calls: 'Live Calls', schedule: 'Scheduling',
    providers: 'Provider Management', forms: 'Intake Forms', settings: 'Practice Settings', mobile: 'Provider Mobile',
  };
  const searchable = ['dashboard', 'calls', 'forms', 'mobile', 'providers'].includes(model.view);
  return <div className="min-h-screen bg-gray-50 text-gray-900 lg:grid lg:grid-cols-[16rem_minmax(0,1fr)]">
    <aside className="border-b border-gray-200 bg-white lg:border-b-0 lg:border-r">
      <div className="flex h-16 items-center border-b border-gray-200 px-5">
        <a href="/queue"><img alt="Empathra" src="/assets/empathra-logo.png" className="h-10" /></a>
      </div>
      <nav className="flex flex-wrap gap-1 px-3 py-3 lg:flex-col lg:py-6" aria-label="Practice navigation">
        {nav.map(({ view, label, path, icon: Icon }) => <a key={view} href={path} aria-current={view === model.view ? 'page' : undefined}
          className={'flex items-center gap-2 rounded-xl px-3 py-2.5 text-sm ' +
            (view === model.view ? 'bg-blue-50 font-medium text-blue-700' : 'text-gray-600 hover:bg-gray-50')}>
          <Icon size={18} aria-hidden="true" />{label}</a>)}
      </nav>
    </aside>
    <div className="min-w-0">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-gray-200 bg-white px-4 py-3 sm:px-8">
        {searchable ? <label className="relative min-w-40 flex-1 sm:max-w-md">
          <Search aria-hidden="true" size={16} className="absolute left-3 top-3 text-gray-500" />
          <input type="search" aria-label="Search this screen" placeholder="Search this screen" value={search}
            onChange={event => setSearch(event.currentTarget.value)}
            className="w-full rounded-xl bg-gray-50 py-2.5 pl-9 pr-3 text-sm" />
        </label> : <span className="font-medium">{model.practice}</span>}
        <div className="flex items-center gap-3">
          <a href="/provider-mobile" className={actionStyle} aria-label={model.review + ' requests awaiting review'}>
            <Bell size={16} aria-hidden="true" />{model.review}
          </a>
          <div className="hidden text-right text-sm sm:block"><strong>S. Freud</strong><p className="text-xs text-gray-500">Practice Admin</p></div>
          <div className="grid h-9 w-9 place-items-center rounded-full bg-gradient-to-br from-blue-500 to-purple-600 text-sm text-white" aria-hidden="true">SF</div>
        </div>
      </header>
      <main className={'mx-auto max-w-[1400px] space-y-6 p-4 sm:p-8 ' + (model.view === 'mobile' ? 'lg:max-w-2xl' : '')}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div><h1 className="text-3xl font-semibold">{titles[model.view]}</h1>
            <p className="mt-2 text-sm text-gray-600">{model.practice} · Fictional practice</p></div>
          <a href={nav.find(item => item.view === model.view)?.path ?? '/queue'} className={actionStyle}><RefreshCw size={16} />Refresh</a>
        </div>

        {model.view === 'dashboard' && <DashboardView model={model} requests={requests} calls={calls} />}
        {model.view === 'calls' && <div className="grid gap-6 xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
          <Panel title="Emma call activity" subtitle="Recorded intents, text handoffs, and appointment outcomes">
            <ActivityList items={calls} empty="No recorded calls match this view." />
          </Panel>
          <Panel title="Awaiting practice review" trailing={<Activity className="text-blue-600" size={20} />}>
            <ActivityList items={requests.filter(item => item.state === 'review')} empty="No requests awaiting review." />
          </Panel>
        </div>}
        {model.view === 'schedule' && <CalendarView model={model} />}
        {model.view === 'providers' && <Panel title="Counselor directory">
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {model.providers.filter(item => [item.name, item.specialties, item.payment].join(' ').toLowerCase().includes(search.toLowerCase())).map(item =>
              <article key={item.id} className="space-y-3 rounded-xl border border-gray-200 p-4">
                <img src={'/assets/' + item.id + '.png'} alt="" className="h-16 w-16 rounded-full object-cover" />
                <h3 className="font-semibold">{item.name}</h3>
                <p className="text-sm text-gray-700">{item.specialties}</p>
                <p className="text-sm text-gray-600">{item.payment}</p>
                <a className={actionStyle} href={'/provider-mobile?provider=' + item.id}>Open review queue</a>
              </article>)}
          </div>
        </Panel>}
        {model.view === 'forms' && <Panel title="Recent intake requests" subtitle="Counselor selection, eligibility, and review status">
          <ActivityList items={requests} empty="No intake requests match this view." />
        </Panel>}
        {model.view === 'settings' && <SettingsView model={model} />}
        {model.view === 'mobile' && <>
          <label className="block rounded-xl border border-gray-200 bg-white p-4 text-sm font-medium">Counselor
            <select className="ml-2 max-w-full rounded-lg border border-gray-200 bg-white p-2"
              value={provider}
              onChange={event => {
                setProvider(event.currentTarget.value);
                history.replaceState(null, '', '/provider-mobile');
              }}>
              <option value="">All counselors</option>
              {model.providers.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
          </label>
          <Panel title="Awaiting review" trailing={<a href="/therapist-demo" className={actionStyle}>Try a sample review</a>}>
            <ActivityList items={mobileRequests} empty="No requests waiting for this counselor." />
          </Panel>
          <Panel title="Confirmed appointments">
            <ActivityList items={mobileBookings} empty="No appointments booked yet." />
          </Panel>
        </>}
      </main>
    </div>
  </div>;
}

const container = document.getElementById('root')!;
createRoot(container).render(<Workspace model={JSON.parse(container.dataset.dashboard!)} />);
