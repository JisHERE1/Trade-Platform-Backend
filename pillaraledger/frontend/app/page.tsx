"use client";

export default function LoginPage() {
  const API_URL =
    process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

  const handleConnect = () => {
    window.location.href = `${API_URL}/auth/xero`;
  };

  return (
    <main className="min-h-screen bg-white flex items-center justify-center px-4">
      <div className="w-full max-w-md">
        {/* Brand */}
        <div className="text-center mb-10">
          <div className="inline-flex items-center justify-center w-12 h-12 rounded-xl bg-gray-900 mb-4">
            <span className="text-white font-bold text-lg">PL</span>
          </div>
          <h1 className="text-2xl font-bold text-gray-900">PillaraLedger</h1>
          <p className="text-gray-500 text-sm mt-1">
            Automated document chasing for UK accountancy practices
          </p>
        </div>

        {/* Card */}
        <div className="border border-gray-200 rounded-2xl p-8 bg-gray-50">
          <h2 className="text-lg font-semibold text-gray-800 mb-1">
            Connect your Xero account
          </h2>
          <p className="text-sm text-gray-500 mb-6 leading-relaxed">
            PillaraLedger syncs your Xero clients and sends personalised,
            AI-written chase emails automatically. Connect once, then let it
            run.
          </p>

          <button
            onClick={handleConnect}
            className="w-full flex items-center justify-center gap-3 bg-[#13B5EA] hover:bg-[#0ea3d4] active:bg-[#0c94c1] text-white font-semibold py-3 px-6 rounded-xl transition-colors duration-150 focus:outline-none focus:ring-2 focus:ring-[#13B5EA] focus:ring-offset-2"
          >
            {/* Xero-style X icon */}
            <svg
              width="20"
              height="20"
              viewBox="0 0 20 20"
              fill="none"
              aria-hidden="true"
            >
              <circle cx="10" cy="10" r="10" fill="white" fillOpacity="0.25" />
              <path
                d="M6.5 6.5L13.5 13.5M13.5 6.5L6.5 13.5"
                stroke="white"
                strokeWidth="2.2"
                strokeLinecap="round"
              />
            </svg>
            Sign in with Xero
          </button>

          <p className="text-xs text-gray-400 text-center mt-4">
            You will be redirected to Xero to authorise read access to your
            contacts and invoices.
          </p>
        </div>

        {/* Feature list */}
        <div className="mt-8 grid grid-cols-3 gap-4 text-center">
          <div className="p-3">
            <div className="text-xl font-bold text-gray-800 mb-1">Live</div>
            <div className="text-xs text-gray-400">Xero sync</div>
          </div>
          <div className="p-3">
            <div className="text-xl font-bold text-gray-800 mb-1">AI</div>
            <div className="text-xs text-gray-400">Personalised emails</div>
          </div>
          <div className="p-3">
            <div className="text-xl font-bold text-gray-800 mb-1">Auto</div>
            <div className="text-xs text-gray-400">3-stage escalation</div>
          </div>
        </div>
      </div>
    </main>
  );
}
