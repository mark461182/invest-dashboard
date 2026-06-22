import type { MetadataRoute } from "next";

/** PWA manifest — 홈 화면에 설치 시 standalone 앱처럼 동작 */
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "투자 대시보드",
    short_name: "대시보드",
    description: "개인 투자 대시보드 — 한국/미국 주식 펀더멘탈 + 이벤트 드리븐",
    start_url: "/",
    display: "standalone",
    background_color: "#0e1011",
    theme_color: "#0e1011",
    orientation: "portrait",
    icons: [
      { src: "/icon-192.png", sizes: "192x192", type: "image/png", purpose: "any" },
      { src: "/icon-512.png", sizes: "512x512", type: "image/png", purpose: "any" },
      { src: "/icon-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
    ],
  };
}
