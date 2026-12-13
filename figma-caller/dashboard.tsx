import { createRoot } from 'react-dom/client';
import {
  Activity, AlertCircle, Calendar, ChevronRight, ClipboardList, Clock,
  LayoutDashboard, Phone, RefreshCw, User, Wallet
} from 'lucide-react';
import { HealthcareKPICard } from './HealthcareKPICard';
import './style.css';

type Action = { label: string; path: string; call?: string };
type Item = { title: string; detail: string; status: string; actions: Action[]; payment?: string };
type Model = {
  month: string; calls: number; booked: number; review: number; attention: number;
  callActivity: Item[]; requests: Item[]; appointments: Item[];
};

const nav = [
  { label: 'Dashboard', path: '/queue', icon: LayoutDashboard },
  { label: 'Live Calls', path: '#live-calls', icon: Phone },
  { label: 'Scheduling', path: '/scheduling', icon: Calendar },
  { label: 'Remittance', path: '/remittance', icon: Wallet },
  { label: 'Call scenarios', path: '/', icon: ClipboardList },
];

function Actions({ actions }: { actions: Action[] }) {
  return <div className="flex flex-wrap gap-2">
    {actions.map(action => action.path.startsWith('/request/') && action.path.split('/').length === 3
      ? <a key={action.label} href={action.path} className="text-sm font-medium text-blue-700 hover:underline">{action.label}</a>
      : <form key={action.label} method="post" action={action.path}>
        {action.call && <input type="hidden" name="call_sid" value={action.call} />}
        <button className="rounded-lg border border-blue-200 px-3 py-1.5 text-sm font-medium text-blue-700 hover:bg-blue-50">{action.label}</button>
      </form>)}
  </div>;
}

function ActivityPanel({ id, title, subtitle, icon: Icon, items, empty, link }: {
  id?: string; title: string; subtitle: string; icon: typeof Phone; items: Item[];
  empty: string; link?: string;
}) {
  return <section id={id} className="min-w-0 rounded-xl border border-gray-200 bg-white p-5 sm:p-6">
    <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
      <div className="flex items-center gap-3">
        <div className="rounded-lg bg-blue-50 p-2"><Icon className="h-5 w-5 text-blue-600" /></div>
        <div><h2 className="text-lg font-semibold text-gray-900">{title}</h2>
          <p className="text-sm text-gray-500">{subtitle}</p></div>
      </div>
      {link && <a href={link} className="flex items-center text-sm font-medium text-blue-700">View schedule <ChevronRight size={16} /></a>}
    </div>
    {items.length ? <ul className="max-h-[32rem] space-y-3 overflow-auto">
      {items.map((item, index) => <li key={index} className="space-y-3 rounded-xl border border-gray-200 p-4 hover:border-blue-200">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div><p className="font-semibold text-gray-900">{item.title}</p>
            {item.detail && <p className="mt-1 text-sm text-gray-500">{item.detail}</p>}
            {item.payment && <p className="mt-1 text-sm font-medium text-green-700">{item.payment}</p>}</div>
          <span className="rounded-full bg-blue-50 px-2.5 py-1 text-xs font-medium text-blue-800">{item.status}</span>
        </div>
        <Actions actions={item.actions} />
      </li>)}
    </ul> : <p className="rounded-lg bg-gray-50 p-4 text-sm text-gray-600">{empty}</p>}
  </section>;
}

function Dashboard({ model }: { model: Model }) {
  return <div className="min-h-screen bg-gray-50 text-gray-900 lg:grid lg:grid-cols-[16rem_minmax(0,1fr)]">
    <aside className="border-b border-gray-200 bg-white lg:border-r lg:border-b-0">
      <div className="flex h-16 items-center border-b border-gray-200 px-6">
        <a href="/queue"><img alt="Empathra" src="/assets/empathra-logo.png" className="h-10" /></a>
      </div>
      <nav className="flex flex-wrap gap-1 px-3 py-3 lg:flex-col lg:py-6" aria-label="Practice navigation">
        {nav.map(({ label, path, icon: Icon }, index) => <a key={label} href={path}
          aria-current={index === 0 ? 'page' : undefined}
          className={'flex items-center gap-2 rounded-xl px-3 py-2.5 text-sm ' + (index === 0 ? 'bg-blue-50 font-medium text-blue-700' : 'text-gray-600 hover:bg-gray-50')}>
          <Icon size={18} />{label}</a>)}
      </nav>
    </aside>
    <div className="min-w-0">
      <header className="flex h-16 items-center justify-between gap-4 border-b border-gray-200 bg-white px-4 sm:px-8">
        <span className="font-medium text-gray-700">Willow Creek Therapy</span>
        <div className="flex items-center gap-3">
          <div className="text-right text-sm"><strong>S. Freud</strong><p className="text-xs text-gray-500">Practice Admin</p></div>
          <div className="grid h-9 w-9 place-items-center rounded-full bg-gradient-to-br from-blue-500 to-purple-600 text-sm text-white">SF</div>
        </div>
      </header>
      <main className="mx-auto max-w-[1400px] space-y-6 p-4 sm:p-8">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div><h1 className="mb-2 text-3xl font-semibold">Operational Dashboard</h1>
            <p className="text-gray-500">Fictional practice · Emma calls and appointment activity</p></div>
          <a href="/queue" className="flex items-center gap-2 rounded-xl border border-gray-200 bg-white px-4 py-2 text-sm font-medium"><RefreshCw size={16} /> Refresh</a>
        </div>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <HealthcareKPICard title={'Emma calls · ' + model.month} value={String(model.calls)} icon={Phone} iconBgColor="bg-blue-50" iconColor="text-blue-600" />
          <HealthcareKPICard title="Appointments booked" value={String(model.booked)} icon={Calendar} iconBgColor="bg-green-50" iconColor="text-green-600" />
          <HealthcareKPICard title="Awaiting review" value={String(model.review)} icon={Clock} iconBgColor="bg-purple-50" iconColor="text-purple-600" />
          <HealthcareKPICard title="Needs attention" value={String(model.attention)} icon={AlertCircle} iconBgColor="bg-orange-50" iconColor="text-orange-600" />
        </div>
        <div className="grid gap-6 xl:grid-cols-2">
          <ActivityPanel id="live-calls" title="Live Call Activity" subtitle="Recent Emma requests and outcomes" icon={Activity}
            items={model.callActivity} empty="No Emma requests recorded yet." />
          <ActivityPanel title="Schedule Overview" subtitle="Confirmed appointments in this demo session" icon={Calendar}
            items={model.appointments} empty="No appointments booked yet." link="/scheduling" />
        </div>
        <ActivityPanel title="Practice Queue" subtitle="Intake requests and staff actions in this demo session" icon={User}
          items={model.requests} empty="No intake requests yet." />
      </main>
    </div>
  </div>;
}

const container = document.getElementById('root')!;
createRoot(container).render(<Dashboard model={JSON.parse(container.dataset.dashboard!)} />);
