import type { CapacitorConfig } from '@capacitor/cli';

const config: CapacitorConfig = {
  appId: 'app.haven.homesense',
  appName: 'Haven',
  webDir: 'dist',
  plugins: {
    CapacitorHttp: { enabled: true },
    CapacitorCookies: { enabled: true },
  },
  android: {
    allowMixedContent: false,
  },
  server: {
    // During development you can set a live reload URL here.
    // For production APK this is left empty so the app loads from bundled assets.
    cleartext: false,
  },
};

export default config;
