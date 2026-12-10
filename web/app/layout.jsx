import "./globals.css";

export const metadata = {
  title: "Calibration Lab · rca-agent",
  description: "Root-cause analysis with confidence that is checked against measured accuracy.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
