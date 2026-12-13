import { Shield, ChevronRight, Video, MapPin } from 'lucide-react';
const mariaRiveraImg = '/assets/maria.png';
const jamesChenImg = '/assets/james.png';
const sarahWilliamsImg = '/assets/sarah.png';

export function MobileSchedulingScreen({ requestId, allowed, coverageNote }: { requestId: string; allowed: string[]; coverageNote: string }) {
  return (
    <div className="min-h-screen bg-gray-50">

      {/* Header */}
      <div className="bg-white border-b border-gray-100 px-6 py-4 sticky top-0 z-10">
        <div className="flex items-center gap-3 mb-1">
          <div className="w-10 h-10 bg-gradient-to-br from-[#1B3FBF] to-[#4A6FFF] rounded-full flex items-center justify-center">
            <span className="text-white text-sm font-semibold">E</span>
          </div>
          <div>
            <p className="text-sm font-semibold text-gray-900">Find Your Therapist</p>
            <p className="text-xs text-gray-500">{allowed.length} demo {allowed.length === 1 ? "provider" : "providers"}</p>
          </div>
        </div>
      </div>

      {/* Insurance Banner */}
      <div className="bg-blue-50 border-b border-blue-100 px-6 py-3">
        <div className="flex items-center gap-2">
          <div className="w-5 h-5 bg-blue-100 rounded-full flex items-center justify-center">
            <Shield className="w-3 h-3 text-[#1B3FBF]" />
          </div>
          <p className="text-sm text-blue-900">
            {coverageNote}
          </p>
        </div>
      </div>

      <a href={`/request/${requestId}?coverage=change`} className="mx-5 mt-4 inline-block text-sm font-semibold text-blue-700">
        Change insurance or payment choice
      </a>

      {/* Therapist Cards */}
      <div className="px-5 py-6 space-y-4">
        {/* Dr. Maria Rivera */}
        {allowed.includes("maria") && (
        <div className="bg-white rounded-2xl border border-gray-200 overflow-hidden shadow-sm">
          <div className="p-5">
            {/* Profile Header */}
            <div className="flex items-start gap-4 mb-4">
              <div className="w-16 h-16 rounded-full bg-gradient-to-br from-blue-400 to-purple-500 flex-shrink-0 overflow-hidden">
                <img src={mariaRiveraImg} alt="Maria Rivera" className="w-full h-full object-cover" />
              </div>
              <div className="flex-1 min-w-0">
                <h3 className="text-lg font-bold text-gray-900 mb-0.5">Maria Rivera</h3>
                <p className="text-sm font-semibold text-[#1B3FBF] mb-2">LCSW</p>
                <p className="text-[13px] text-gray-600 leading-relaxed">
                  Specializes in anxiety, depression, and work-life balance using CBT and mindfulness approaches.
                </p>
              </div>
            </div>

            {/* Details */}
            <div className="space-y-2.5 mb-4">
              <div className="flex items-center gap-2 text-sm text-gray-600">
                <Video className="w-4 h-4 text-purple-600 flex-shrink-0" />
                <span>Telehealth available</span>
              </div>
              <div className="flex items-center gap-2 text-sm text-gray-600">
                <MapPin className="w-4 h-4 text-blue-600 flex-shrink-0" />
                <span>In-person demo visits</span>
              </div>
            </div>

            <div className="flex flex-wrap gap-2 mb-4">
<span className="px-2.5 py-1 bg-green-50 text-green-700 text-xs font-medium rounded-full border border-green-200">Aetna</span>
<span className="px-2.5 py-1 bg-green-50 text-green-700 text-xs font-medium rounded-full border border-green-200">Self-pay</span>
</div>

            {/* CTA Button */}
            <form method="post" action={`/request/${requestId}/choose`}>
<input type="hidden" name="provider" value="maria" />
<button className="w-full bg-[#1B3FBF] text-white py-3.5 rounded-xl font-semibold text-[15px] hover:bg-[#152F99] transition-colors flex items-center justify-center gap-2">
              Continue with this therapist
              <ChevronRight className="w-4 h-4" />
            </button>
</form>
          </div>
        </div>
        )}

        {/* Dr. James Chen */}
        {allowed.includes("james") && (
        <div className="bg-white rounded-2xl border border-gray-200 overflow-hidden shadow-sm">
          <div className="p-5">
            {/* Profile Header */}
            <div className="flex items-start gap-4 mb-4">
              <div className="w-16 h-16 rounded-full bg-gradient-to-br from-teal-400 to-blue-500 flex-shrink-0 overflow-hidden">
                <img src={jamesChenImg} alt="James Chen" className="w-full h-full object-cover" />
              </div>
              <div className="flex-1 min-w-0">
                <h3 className="text-lg font-bold text-gray-900 mb-0.5">James Chen</h3>
                <p className="text-sm font-semibold text-[#1B3FBF] mb-2">LMHC</p>
                <p className="text-[13px] text-gray-600 leading-relaxed">
                  Focuses on stress management, career transitions, and relationship counseling with a solution-focused approach.
                </p>
              </div>
            </div>

            {/* Details */}
            <div className="space-y-2.5 mb-4">
              <div className="flex items-center gap-2 text-sm text-gray-600">
                <Video className="w-4 h-4 text-purple-600 flex-shrink-0" />
                <span>Telehealth available</span>
              </div>
              <div className="flex items-center gap-2 text-sm text-gray-600">
                <MapPin className="w-4 h-4 text-blue-600 flex-shrink-0" />
                <span>Oakland office</span>
              </div>
            </div>

            <div className="flex flex-wrap gap-2 mb-4">
<span className="px-2.5 py-1 bg-green-50 text-green-700 text-xs font-medium rounded-full border border-green-200">Cigna</span>
<span className="px-2.5 py-1 bg-green-50 text-green-700 text-xs font-medium rounded-full border border-green-200">Self-pay</span>
</div>

            {/* CTA Button */}
            <form method="post" action={`/request/${requestId}/choose`}>
<input type="hidden" name="provider" value="james" />
<button className="w-full bg-[#1B3FBF] text-white py-3.5 rounded-xl font-semibold text-[15px] hover:bg-[#152F99] transition-colors flex items-center justify-center gap-2">
              Continue with this therapist
              <ChevronRight className="w-4 h-4" />
            </button>
</form>
          </div>
        </div>
        )}

        {/* Dr. Sarah Williams */}
        {allowed.includes("sarah") && (
        <div className="bg-white rounded-2xl border border-gray-200 overflow-hidden shadow-sm">
          <div className="p-5">
            {/* Profile Header */}
            <div className="flex items-start gap-4 mb-4">
              <div className="w-16 h-16 rounded-full bg-gradient-to-br from-pink-400 to-rose-500 flex-shrink-0 overflow-hidden">
                <img src={sarahWilliamsImg} alt="Sarah Williams" className="w-full h-full object-cover" />
              </div>
              <div className="flex-1 min-w-0">
                <h3 className="text-lg font-bold text-gray-900 mb-0.5">Sarah Williams</h3>
                <p className="text-sm font-semibold text-[#1B3FBF] mb-2">LPC</p>
                <p className="text-[13px] text-gray-600 leading-relaxed">
                  Specializes in trauma recovery, life transitions, and personal growth using EMDR and narrative therapy.
                </p>
              </div>
            </div>

            {/* Details */}
            <div className="space-y-2.5 mb-4">
              <div className="flex items-center gap-2 text-sm text-gray-600">
                <MapPin className="w-4 h-4 text-blue-600 flex-shrink-0" />
                <span>Berkeley office (in-person only)</span>
              </div>
            </div>

            <div className="flex flex-wrap gap-2 mb-4">
<span className="px-2.5 py-1 bg-green-50 text-green-700 text-xs font-medium rounded-full border border-green-200">Blue Cross</span>
<span className="px-2.5 py-1 bg-green-50 text-green-700 text-xs font-medium rounded-full border border-green-200">Self-pay</span>
</div>

            {/* CTA Button */}
            <form method="post" action={`/request/${requestId}/choose`}>
<input type="hidden" name="provider" value="sarah" />
<button className="w-full bg-[#1B3FBF] text-white py-3.5 rounded-xl font-semibold text-[15px] hover:bg-[#152F99] transition-colors flex items-center justify-center gap-2">
              Continue with this therapist
              <ChevronRight className="w-4 h-4" />
            </button>
</form>
          </div>
        </div>
        )}
      </div>

      <footer className="px-5 pb-6 text-center text-xs text-gray-500">
        Empathra alpha · Willow Creek Therapy is a fictional practice.
      </footer>
    </div>
  );
}
