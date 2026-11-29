# Figma ↔ code

Figma file: **Decisionai – Dashboard UI** (`WWa1nbXrnqmvR45oCZqbo8`).

## Colours and type (design tokens)

The colour variables (collection *Decisionai colours*, modes **Light** and **Dark**) and text styles were exported to
`figma/tokens.json`. `npm run tokens` turns them into `frontend/src/styles/tokens.css`:

- every colour becomes a CSS variable, e.g. `Text/Primary` → `--text-primary`
- the Dark mode values go under `[data-theme='dark']`, which the Settings → Dark mode toggle sets
- text styles become `--type-<style>-size` / `-weight` / `-line`

Change a colour in Figma, export again, run `npm run tokens`, and the website changes with it. CI fails if
`tokens.css` is not regenerated after `tokens.json` changes.

## Components

| Figma component (node) | Properties | React component |
|---|---|---|
| Button (2:15) | Type: Primary, Secondary · Size: Default, Small · Label | `Button` in `frontend/src/components/ui.tsx` (`variant`, `size`) |
| Pill (2:31) | Tone: Good, Warning, Critical, Info, Neutral · Label | `Pill` (`tone`) |
| Nav Item (2:42) | State: Default, Active · Label | `Layout` sidebar link, `.nav-item[aria-current=page]` |
| Input (2:47) | Label, Placeholder | `Input` |
| KPI Card (2:52) | Label, Value, Note | `KpiCard` |
| Action Card (2:88) | Tone: Critical, Serious, Info, Warning, Neutral · Title, Count, Note | `ActionCard` (`tone`) |
| Sidebar (2:138) | 10 nav items incl. Notifications with unread badge | `Layout` in `frontend/src/components/Layout.tsx` |
| Toggle (8:380) | State: On, Off | `Toggle` (`checked`) |

## Screens

| Figma frame (light / dark) | Route | Page |
|---|---|---|
| Login 3:21 / 8:648 | `#/login` | `pages/Auth.tsx` `LoginPage` |
| Sign up 3:61 / 8:680 | `#/signup` | `pages/Auth.tsx` `SignupPage` |
| Overview 5:51 / 8:729 | `#/overview` | `pages/Overview.tsx` |
| Upload data 5:225 / 8:822 | `#/upload` | `pages/Upload.tsx` |
| Forecasts 6:179 / 8:919 | `#/forecasts` | `pages/Forecasts.tsx` |
| Inventory actions 6:341 / 8:1038 | `#/inventory` | `pages/Inventory.tsx` |
| Customers 7:266 / 8:1164 | `#/customers` | `pages/Customers.tsx` |
| AI assistant 7:457 / 8:1287 | `#/assistant` | `pages/Assistant.tsx` |
| Settings 8:381 / 8:1328 | `#/settings` | `pages/Settings.tsx` |
| Admin 8:483 / 8:1370 | `#/admin` | `pages/Admin.tsx` |
| Notifications 21:1211 / 22:1294 | `#/notifications` | `pages/Notifications.tsx` |
| Profile 21:1391 / 22:1379 | `#/profile` | `pages/Profile.tsx` |
| Plan and Billing 21:1531 / 22:1415 | `#/billing` | `pages/Billing.tsx` |
| Forgot Password 22:1211 / 22:1509 | `#/forgot-password` | `pages/Account.tsx` `ForgotPasswordPage` |
| Reset Password 22:1253 / 22:1540 | `#/reset-password?token=…` | `pages/Account.tsx` `ResetPasswordPage` |

The website adds a **Sales** screen (`pages/Sales.tsx`) that is not in the Figma file.
Each Figma component's description says which React component it is, shows how to use it, and links to the file on GitHub
(Dev Mode → Documentation). Figma's Code Connect feature needs an Organization or Enterprise plan; on Professional
these description links do the same job.
