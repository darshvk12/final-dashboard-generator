const path = require('path');

module.exports = {
  webpack: {
    alias: {
      // keep '@' -> src for most imports
      '@': path.resolve(__dirname, 'src'),
      // map '@/components/*' -> <repo-root>/components/* for UI components that live at repo root
      '@/components': path.resolve(__dirname, 'components'),
      // map '@/lib/*' -> <repo-root>/lib/* for shared utilities at repo root
      '@/lib': path.resolve(__dirname, 'lib'),
    },
  },
};