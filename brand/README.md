# Penstroke brand files

The mark is the letter P in two parts. The straight stem is what the agent drafts. The blue stroke is the person who signs. The gap is the stop in between: never close it.

| Need | Use |
| --- | --- |
| README, docs, light background | `logo/svg/penstroke-wordmark-color.svg` |
| Dark background | `logo/svg/penstroke-wordmark-on-dark.svg` |
| One colour print | `logo/svg/penstroke-wordmark-black.svg` or `-white.svg` |
| Website | everything in `web/`, tags in `web/head.html` |
| iPhone, iPad | `ios/AppIcon-1024.png`, dark version beside it. The system rounds the corners. |
| Android | `android/`. Layers go in `res/drawable-xxxhdpi`, `ic_launcher.xml` in `res/mipmap-anydpi-v26`, `colors.xml` in `res/values`. |
| Windows, macOS, Linux | `desktop/penstroke.ico`, `.icns`, `-512.png` |
| GitHub and social | `social/social-preview.png`, `avatar-800.png`, `header-1500x500.png` |
| App start screen | `splash/` |

## README header that follows light and dark mode

```html
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="brand/logo/svg/penstroke-wordmark-on-dark.svg">
  <img src="brand/logo/svg/penstroke-wordmark-color.svg" alt="Penstroke" width="360">
</picture>
```

## Colours

| Name | Hex | Use | Contrast |
| --- | --- | --- | --- |
| Navy | `#10233A` | Text, dark background | 15.9 on white |
| Blue | `#1F5BFF` | The stroke, links and buttons on white | 5.3 on white |
| Blue on dark | `#6E96FF` | The stroke and links on navy | 5.6 on navy |

Do not put `#1F5BFF` on navy. The contrast is only 3.0. CSS variables are in `tokens.css`.

## Rules

- Keep clear space around the logo at least as wide as the stem is thick, doubled.
- Wordmark no narrower than 110 px. Below that, use the icon.
- At 16 and 32 px use `web/favicon.svg` or the `.ico`. It is redrawn for small sizes.
- Do not recolour, stretch, tilt, outline, add shadows, or close the gap.

Letters are outlines based on [Manrope](https://github.com/googlefonts/manrope), SIL Open Font License 1.1. The interface may use the same font.
