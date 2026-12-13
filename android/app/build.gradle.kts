plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
    id("com.chaquo.python")
}

val engineAssets = layout.buildDirectory.dir("generated/engineAssets")
val bundleEngine by tasks.registering(Zip::class) {
    from(rootProject.projectDir.parentFile) {
        include("*.py", "*.lua", "*.json", "data/**", "mods/**", "assets/**", "audio/**", "roma_map/**", "map_data/**")
        exclude("**/__pycache__/**", "**/*.pyc", "**/.git/**", "**/roma_save*.json", "**/roma_settings.json", "**/*.log", "**/*.bak", "**/*.tmp")
    }
    destinationDirectory.set(engineAssets)
    archiveFileName.set("roma-engine.zip")
    isPreserveFileTimestamps = false
    isReproducibleFileOrder = true
}

android {
    namespace = "com.romaaeterna.android"
    compileSdk = 35
    defaultConfig {
        applicationId = "com.romaaeterna.android"
        minSdk = 24
        targetSdk = 35
        versionCode = 1
        versionName = "5.0.0-alpha01"
        ndk { abiFilters += listOf("arm64-v8a", "x86_64") }
    }
    buildFeatures { compose = true }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    sourceSets.getByName("main").assets.srcDir(engineAssets)
}
tasks.named("preBuild").configure { dependsOn(bundleEngine) }

chaquopy {
    defaultConfig {
        version = "3.12"
    }
}

dependencies {
    implementation("com.caverock:androidsvg-aar:1.4")
    implementation(platform("androidx.compose:compose-bom:2024.12.01"))
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.lifecycle:lifecycle-viewmodel-ktx:2.8.7")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")
}
