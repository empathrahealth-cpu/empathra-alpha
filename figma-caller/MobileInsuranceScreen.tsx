import { PracticeBrand } from './PracticeBrand';
import { Camera } from 'lucide-react';
import { useEffect, useState } from 'react';

export function MobileInsuranceScreen({ requestId, options, inactive, practice }: { requestId: string; options: string[]; inactive: boolean; practice: string }) {
  const [image, setImage] = useState<File>();
  const [preview, setPreview] = useState('');
  const [status, setStatus] = useState('');
  const [card, setCard] = useState<{ payer: string; memberId: string; groupNumber: string }>();
  const [plan, setPlan] = useState('');
  useEffect(() => {
    if (!image) return;
    const url = URL.createObjectURL(image);
    const scan = new AbortController();
    setPreview(url);
    setStatus('Reading your sample card…');
    const fallback = 'We couldn’t read the card. Try another photo or choose a sample plan below.';
    const deadline = window.setTimeout(() => {
      scan.abort();
      setStatus(fallback);
    }, 45000);

    async function readCard() {
      try {
        const { scanInsuranceCard } = await import('./scanInsuranceCard');
        const result = await scanInsuranceCard(url, scan.signal);
        if (scan.signal.aborted) return;
        if (!result.payer && !result.memberId && !result.groupNumber) {
          setStatus(fallback);
          return;
        }
        setCard(result);
        setStatus('Review the details against your sample card.');
      } catch {
        if (!scan.signal.aborted) setStatus(fallback);
      } finally {
        window.clearTimeout(deadline);
      }
    }
    void readCard();

    return () => {
      window.clearTimeout(deadline);
      scan.abort();
      URL.revokeObjectURL(url);
    };
  }, [image]);
  const suggestedPlan = card && options.includes(card.payer) ? card.payer : '';

  function selectPhoto(file?: File) {
    setImage(file);
    setPreview('');
    setCard(undefined);
    setStatus('');
  }

  return (
    <div className="min-h-screen bg-white flex flex-col">
      {/* Header */}
      <div className="bg-white border-b border-gray-100 px-6 py-4 sticky top-0 z-10">
        <PracticeBrand name={practice} />
      </div>

      {/* Chat Messages */}
      <div className="flex-1 px-5 py-6 space-y-4 overflow-y-auto pb-32">
        {/* Previous messages context */}
        <div className="flex gap-3">
          <span className="mt-1 grid h-8 w-8 shrink-0 place-items-center rounded-full bg-[#e8f0ea] text-sm font-semibold text-[#244a3c]" aria-hidden="true">E</span>
          <div className="flex-1">
            <div className="bg-gray-50 rounded-2xl rounded-tl-sm px-4 py-3.5 max-w-[280px]">
              <p className="text-[15px] text-gray-900 leading-relaxed">
                How would you like to pay for your visit?
              </p>
            </div>
          </div>
        </div>


        {inactive && <p role="status" className="rounded-xl bg-amber-50 p-4 text-sm text-amber-900">
          This sample policy returned inactive coverage. Choose another sample plan or continue with self-pay.
        </p>}
        <section className="space-y-3 rounded-2xl border border-gray-200 p-4">
          <h2 className="text-base font-semibold text-gray-900">Scan a sample insurance card</h2>
          <p className="text-sm text-gray-600">Use a fictional card. Capture the front in good light. The photo and card numbers stay in this browser.</p>
          <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-blue-200 px-3 py-2 font-semibold text-blue-700 focus-within:ring-2 focus-within:ring-blue-500">
            <Camera size={18} aria-hidden="true" />
            {image ? 'Retake card photo' : 'Take card photo'}
            <input className="sr-only" type="file" accept="image/*" capture="environment"
              onChange={event => {
                const file = event.currentTarget.files?.[0];
                if (file) selectPhoto(file);
                event.currentTarget.value = '';
              }} />
          </label>
          {image && <>
            {preview && <img src={preview} alt="Sample insurance card preview" className="max-h-48 rounded-lg object-contain" />}
            <p role="status" className="text-sm text-gray-600">{status}</p>
            {card && <div className="space-y-2 text-sm text-gray-700">
              {card.payer && <p>Insurer detected <strong>{card.payer}</strong></p>}
              <label className="block">Member ID
                <input value={card.memberId} autoComplete="off" spellCheck={false} onChange={event => setCard({ ...card, memberId: event.currentTarget.value })} className="mt-1 w-full rounded-lg border border-gray-300 p-2" />
              </label>
              <label className="block">Group number
                <input value={card.groupNumber} autoComplete="off" spellCheck={false} onChange={event => setCard({ ...card, groupNumber: event.currentTarget.value })} className="mt-1 w-full rounded-lg border border-gray-300 p-2" />
              </label>
            </div>}
            <button type="button" onClick={() => selectPhoto()} className="text-sm font-medium text-blue-700">Remove photo</button>
          </>}
        </section>
        <form method="post" action={`/request/${requestId}/insurance`} className="space-y-4 rounded-2xl border border-gray-200 p-4">
          <label htmlFor="plan" className="block text-sm font-semibold text-gray-900">Sample insurance plan or self-pay</label>
          <select id="plan" name="plan" required value={plan || suggestedPlan} onChange={event => setPlan(event.currentTarget.value)} className="w-full rounded-lg border border-gray-300 p-3 text-gray-900">
            <option value="" disabled>Choose an option</option>
            {options.map(option => <option key={option} value={option}>{option}</option>)}
          </select>
          <p className="text-sm text-gray-500">This check uses fictional data. No member ID or date of birth is needed.</p>
          <button className="w-full rounded-xl bg-[#1B3FBF] px-4 py-3 font-semibold text-white">Continue</button>
        </form>
      </div>
    </div>
  );
}
