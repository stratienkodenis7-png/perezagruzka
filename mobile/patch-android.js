const fs = require('fs');

// 1. android/build.gradle — classpath google-services
let rootGradle = fs.readFileSync('android/build.gradle', 'utf8');
if (!rootGradle.includes('com.google.gms:google-services')) {
  rootGradle = rootGradle.replace(
    /dependencies\s*\{/,
    "dependencies {\n        classpath 'com.google.gms:google-services:4.4.2'"
  );
  fs.writeFileSync('android/build.gradle', rootGradle);
}

// 2. android/app/build.gradle — signing + versionCode/Name + google-services
let appGradle = fs.readFileSync('android/app/build.gradle', 'utf8');

if (!appGradle.includes('signingConfigs')) {
  appGradle = appGradle.replace(
    /android\s*\{/,
    `android {
    signingConfigs {
        release {
            storeFile file("../../release.keystore")
            storePassword "perezagruzka123"
            keyAlias "perezagruzka"
            keyPassword "perezagruzka123"
        }
    }`
  );
}
appGradle = appGradle.replace(
  /buildTypes\s*\{([\s\S]*?)release\s*\{([\s\S]*?)\}/,
  (m, pre, body) => {
    if (body.includes('signingConfig')) return m;
    return `buildTypes {${pre}release {${body}            signingConfig signingConfigs.release\n        }`;
  }
);

// versionCode / versionName из BUILD_NUMBER (= GITHUB_RUN_NUMBER)
const buildNumber = parseInt(process.env.BUILD_NUMBER || '0', 10);
if (buildNumber > 0) {
  appGradle = appGradle.replace(/versionCode\s+\d+/, `versionCode ${buildNumber}`);
  appGradle = appGradle.replace(/versionName\s+"[^"]*"/, `versionName "1.0.${buildNumber}"`);
}

if (!appGradle.includes('com.google.gms.google-services')) {
  appGradle += "\napply plugin: 'com.google.gms.google-services'\n";
}
fs.writeFileSync('android/app/build.gradle', appGradle);

// 3. strings.xml — название
const stringsPath = 'android/app/src/main/res/values/strings.xml';
let strings = fs.readFileSync(stringsPath, 'utf8');
const appName = process.env.APP_NAME || 'Перезагрузка';
strings = strings.replace(/<string name="app_name">.*?<\/string>/, `<string name="app_name">${appName}</string>`);
strings = strings.replace(/<string name="title_activity_main">.*?<\/string>/, `<string name="title_activity_main">${appName}</string>`);
fs.writeFileSync(stringsPath, strings);

console.log('Android project patched OK for', appName, '(versionName 1.0.' + buildNumber + ')');
