import { Camera, Shield } from 'lucide-react';
import { useEffect, useState } from 'react';

export function MobileInsuranceScreen({ requestId, options, inactive }: { requestId: string; options: string[]; inactive: boolean }) {
  const [image, setImage] = useState<File>();
  const [preview, setPreview] = useState('');
  useEffect(() => {
    if (!image) {
      setPreview('');
      return;
    }
    const url = URL.createObjectURL(image);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [image]);

  return (
    <div className="min-h-screen bg-white flex flex-col">
      {/* Header */}
      <div className="bg-white border-b border-gray-100 px-6 py-4 sticky top-0 z-10">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 bg-white rounded-full flex items-center justify-center p-1.5 shadow-sm border border-gray-200">
              <img src="/assets/empathra-mark.png" alt="" className="w-full h-full" />
            </div>
            <div>
              <p className="text-sm font-semibold text-gray-900">Emma – AI Assistant</p>
              <div className="flex items-center gap-1.5">
                <Shield className="w-3 h-3 text-[#1B3FBF]" />
                <p className="text-xs text-gray-500">Fictional demo</p>
              </div>
            </div>
          </div>
          <div className="flex items-center gap-1.5 px-2.5 py-1.5 bg-green-50 rounded-full">
            <div className="w-1.5 h-1.5 bg-green-500 rounded-full"></div>
            <span className="text-xs font-medium text-green-700">Demo</span>
          </div>
        </div>
      </div>

      {/* Chat Messages */}
      <div className="flex-1 px-5 py-6 space-y-4 overflow-y-auto pb-32">
        {/* Previous messages context */}
        <div className="flex gap-3">
          <div className="w-8 h-8 bg-white rounded-full flex items-center justify-center flex-shrink-0 mt-1 p-1 shadow-sm border border-gray-200">
            <img src="/assets/empathra-mark.png" alt="" className="w-full h-full" />
          </div>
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
          <h2 className="text-base font-semibold text-gray-900">Practice with a sample card</h2>
          <p className="text-sm text-gray-600">Use a fictional insurance card only. The picture stays on this device.</p>
          <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-blue-200 px-3 py-2 font-semibold text-blue-700 focus-within:ring-2 focus-within:ring-blue-500">
            <Camera size={18} aria-hidden="true" />
            Take sample card photo
            <input className="sr-only" type="file" accept="image/*" capture="environment"
              onChange={event => setImage(event.currentTarget.files?.[0])} />
          </label>
          {image && <>
            {preview && <img src={preview} alt="Sample insurance card preview" className="max-h-48 rounded-lg object-contain" />}
            <p role="status" className="text-sm text-gray-600">Photo selected. Choose a sample plan below to continue.</p>
            <button type="button" onClick={() => setImage(undefined)} className="text-sm font-medium text-blue-700">Remove photo</button>
          </>}
        </section>
        <form method="post" action={`/request/${requestId}/insurance`} className="space-y-4 rounded-2xl border border-gray-200 p-4">
          <label htmlFor="plan" className="block text-sm font-semibold text-gray-900">Sample insurance plan or self-pay</label>
          <select id="plan" name="plan" required defaultValue="" className="w-full rounded-lg border border-gray-300 p-3 text-gray-900">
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
