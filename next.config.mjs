/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  transpilePackages: ['three', 'three-globe', 'three-conic-polygon'],
  async rewrites() {
    return [
      {
        source: '/community/register',
        destination: 'http://127.0.0.1:8002/community/register/',
      },
      {
        source: '/community/register/',
        destination: 'http://127.0.0.1:8002/community/register/',
      },
      {
        source: '/hackathon/submit',
        destination: 'http://127.0.0.1:8002/hackathon/submit/',
      },
      {
        source: '/hackathon/submit/',
        destination: 'http://127.0.0.1:8002/hackathon/submit/',
      },
      {
        source: '/api/:path*',
        destination: 'http://127.0.0.1:8002/api/:path*',
      },
    ];
  },
};

export default nextConfig;
