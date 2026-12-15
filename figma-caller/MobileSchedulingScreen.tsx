import { ArrowLeft, ChevronRight, Shield } from 'lucide-react';
import { PracticeBrand } from './PracticeBrand';

const counselors = [
  {
    id: 'maria',
    name: 'Maria Rivera',
    credential: 'LCSW',
    degree: 'Master of Social Work (MSW)',
    specialties: 'Anxiety, burnout, and life transitions',
    approach: 'Maria helps people find practical ways to manage anxiety and burnout. She draws on cognitive behavioral therapy and mindfulness and works with clients to find exercises they can use between sessions.',
    personal: 'Outside the office, Maria enjoys tending her herb garden and trying new recipes.',
    payments: ['Aetna', 'Self-pay'],
    visits: 'Telehealth and in-person demo visits',
  },
  {
    id: 'james',
    name: 'James Chen',
    credential: 'LMHC',
    degree: 'Master of Arts in Clinical Mental Health Counseling (MA)',
    specialties: 'Relationships, couples, and life transitions',
    approach: 'James helps individuals and couples make sense of patterns they keep running into. He uses solution-focused therapy to help clients define what they want to change and identify a first step.',
    personal: 'James likes hiking and is always looking for a good used bookstore.',
    payments: ['Cigna', 'Self-pay'],
    visits: 'Telehealth and in-person demo visits',
  },
  {
    id: 'sarah',
    name: 'Sarah Williams',
    credential: 'LPC',
    degree: 'Master of Science in Counseling (MS)',
    specialties: 'Trauma recovery, grief, and life transitions',
    approach: 'Sarah takes a collaborative approach to trauma and grief. She works at the client’s pace and draws on EMDR and narrative therapy where appropriate.',
    personal: 'Sarah spends weekends reading mysteries and walking with her dog.',
    payments: ['Blue Cross', 'Self-pay'],
    visits: 'In-person demo visits',
  },
];

const primaryAction = 'flex w-full items-center justify-center gap-2 rounded-xl bg-[#244a3c] px-4 py-3.5 text-center text-sm font-semibold text-white hover:bg-[#19362c]';

export function MobileSchedulingScreen({ requestId, allowed, coverageNote, practice }: { requestId: string; allowed: string[]; coverageNote: string; practice: string }) {
  const path = `/request/${requestId}`;
  const visible = counselors.filter(counselor => allowed.includes(counselor.id));
  const selection = new URLSearchParams(window.location.search).get('counselor');
  const selected = visible.find(counselor => counselor.id === selection);

  return (
    <div className="min-h-screen bg-gray-50">
      <header className="border-b border-gray-100 bg-white px-6 py-4">
        <PracticeBrand name={practice} />
      </header>

      {selected ? (
        <main className="space-y-4 px-5 py-6">
          <a href={path} className="inline-flex min-h-10 items-center gap-2 text-sm font-semibold text-[#244a3c]">
            <ArrowLeft size={16} aria-hidden="true" /> Back to counselors
          </a>
          <article className="space-y-5 rounded-2xl border border-gray-200 bg-white p-5">
            <div className="flex items-center gap-4">
              <img src={`/assets/${selected.id}.png`} alt={selected.name} className="h-20 w-20 shrink-0 rounded-full object-cover" />
              <div>
                <h1 className="text-xl font-semibold text-gray-900">{selected.name}, {selected.credential}</h1>
                <p className="mt-1 text-sm text-gray-600">{selected.degree}</p>
              </div>
            </div>
            <section>
              <h2 className="mb-1 font-semibold text-gray-900">Specialties</h2>
              <p className="text-sm leading-relaxed text-gray-700">{selected.specialties}</p>
            </section>
            <section>
              <h2 className="mb-1 font-semibold text-gray-900">Counseling approach</h2>
              <p className="text-sm leading-relaxed text-gray-700">{selected.approach}</p>
            </section>
            <section>
              <h2 className="mb-1 font-semibold text-gray-900">Outside the office</h2>
              <p className="text-sm leading-relaxed text-gray-700">{selected.personal}</p>
            </section>
            <section>
              <h2 className="mb-1 font-semibold text-gray-900">Payment and visits</h2>
              <p className="text-sm leading-relaxed text-gray-700">{selected.payments.join(' · ')}</p>
              <p className="text-sm leading-relaxed text-gray-700">{selected.visits}</p>
            </section>
            <form method="post" action={`${path}/choose`}>
              <input type="hidden" name="provider" value={selected.id} />
              <button className={primaryAction}>Continue with this therapist</button>
            </form>
          </article>
        </main>
      ) : (
        <main>
          <div className="bg-white px-6 pb-4 pt-5">
            <h1 className="text-xl font-semibold text-gray-900">Find Your Therapist</h1>
            <p className="mt-1 text-sm text-gray-600">{visible.length} demo {visible.length === 1 ? 'counselor' : 'counselors'}</p>
          </div>
          {coverageNote && (
            <div className="flex items-center gap-2 border-b border-blue-100 bg-blue-50 px-6 py-3 text-sm text-blue-900">
              <Shield size={16} className="shrink-0" aria-hidden="true" /> {coverageNote}
            </div>
          )}
          <a href={`${path}?coverage=change`} className="mx-5 mt-4 inline-block text-sm font-semibold text-blue-700">
            Change insurance or payment choice
          </a>
          <div className="space-y-4 px-5 py-6">
            {visible.map(counselor => (
              <article key={counselor.id} className="space-y-4 rounded-2xl border border-gray-200 bg-white p-5">
                <div className="flex items-center gap-3">
                  <img src={`/assets/${counselor.id}.png`} alt={counselor.name} className="h-14 w-14 shrink-0 rounded-full object-cover" />
                  <div>
                    <h2 className="font-semibold text-gray-900">{counselor.name}, {counselor.credential}</h2>
                    <p className="mt-1 text-sm text-gray-700">{counselor.specialties}</p>
                  </div>
                </div>
                <p className="text-sm text-gray-600">{counselor.payments.join(' · ')}</p>
                <a href={`${path}?counselor=${counselor.id}`} className={primaryAction} aria-label={`View ${counselor.name}'s profile`}>
                  View profile <ChevronRight size={16} aria-hidden="true" />
                </a>
              </article>
            ))}
          </div>
        </main>
      )}

      <footer className="px-5 pb-6 text-center text-xs text-gray-500">Fictional practice demo</footer>
    </div>
  );
}
