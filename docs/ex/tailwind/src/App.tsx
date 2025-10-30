function App() {
  return (
    <div className="min-h-screen bg-slate-50 from-blue-50 to-indigo-100 p-8">
      <div className="max-w-4xl mx-auto space-y-8">
        <div className="bg-white rounded-xl shadow-lg p-6">
          <h2 className="text-2xl font-semibold text-gray-700 mb-4">이모지</h2>
          <div className="font-tossface text-6xl text-center space-x-4">
            😀 😍 🚀 💰 🎉
          </div>
        </div>

        <div className="bg-white rounded-xl shadow-lg p-6">
          <h2 className="text-2xl font-semibold text-gray-700 mb-4">
            다양한 크기
          </h2>
          <div className="space-y-4">
            <div className="font-tossface text-2xl">😊 작은 크기</div>
            <div className="font-tossface text-4xl">🎯 보통 크기</div>
            <div className="font-tossface text-6xl">🔥 큰 크기</div>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
          <div className="bg-yellow-100 rounded-lg p-6 text-center hover:shadow-lg transition-shadow">
            <div className="font-tossface text-5xl mb-2">💰</div>
            <p className="text-gray-700 font-medium">토스 송금</p>
          </div>

          <div className="bg-green-100 rounded-lg p-6 text-center hover:shadow-lg transition-shadow">
            <div className="font-tossface text-5xl mb-2">🚀</div>
            <p className="text-gray-700 font-medium">빠른 결제</p>
          </div>

          <div className="bg-pink-100 rounded-lg p-6 text-center hover:shadow-lg transition-shadow">
            <div className="font-tossface text-5xl mb-2">🎉</div>
            <p className="text-gray-700 font-medium">혜택 받기</p>
          </div>
        </div>

        <div className="bg-white rounded-xl shadow-lg p-6">
          <h2 className="text-2xl font-semibold text-gray-700 mb-4">
            텍스트와 함께
          </h2>
          <p className="text-lg text-gray-600">
            토스에서 <span className="font-tossface text-2xl">💰</span> 간편하게
            송금하고
            <span className="font-tossface text-2xl">🎁</span> 혜택도
            받아보세요!
            <span className="font-tossface text-2xl">😊</span>
          </p>
        </div>

        <div className="bg-white rounded-xl shadow-lg p-6">
          <h2 className="text-2xl font-semibold text-gray-700 mb-4">
            이모지를 모아두었어요! 이것 말고도 더 많아요!
          </h2>
          <div className="grid grid-cols-4 sm:grid-cols-6 md:grid-cols-8 gap-4">
            {[
              '😀',
              '😃',
              '😄',
              '😁',
              '😆',
              '😊',
              '🤗',
              '🤩',
              '😍',
              '🥰',
              '😘',
              '🤔',
              '🤯',
              '🚀',
              '💰',
              '🎉',
              '🔥',
              '⭐',
              '💎',
              '🎯',
              '🏆',
              '🎪',
              '🎭',
              '🎨',
            ].map((emoji, index) => (
              <div
                key={index}
                className="font-tossface text-3xl text-center p-2 bg-gray-50 rounded-lg hover:bg-gray-100 transition-colors cursor-pointer"
              >
                {emoji}
              </div>
            ))}
          </div>
        </div>

        <div>
          <a
            href="https://toss.im/tossface"
            className="hover:text-sky-600"
            target="_blank"
          >
            Toss face 사이트로 이동하기
          </a>
        </div>
      </div>
    </div>
  );
}

export default App;
