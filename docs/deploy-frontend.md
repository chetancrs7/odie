# Deploying the frontend

How to put Odie's web app on Vercel. [Deploy the API](deploy.md) first.

## 1. What you are deploying

- A single-page app built with Vite, React 19 and Mantine 7. Vercel only serves its files; there are no serverless functions.
- It talks to the API on Cloud Run, whose address is `VITE_API_BASE_URL`.
- Users sign in at Auth0 or Zitadel, the same provider that the API uses. Guest mode works without an account.

## 2. Prerequisites

- A Vercel account with access to the GitHub repository
- The public address of the deployed API
- The application at the sign-in provider from [step 5 of the API's guide](deploy.md#5-sign-in)

## 3. Deploy to Vercel

1. In Vercel, choose **Add New > Project** and import the repository.
2. Set the **Root Directory** to `frontend`. Vercel recognizes Vite, so leave the build settings as they are.
3. Add the environment variables below for **Production** and **Preview**.
4. Deploy, and note the address. The project's name decides it: `odie` becomes `https://odie.vercel.app` if that is still free. The rest of this guide calls it `https://<your-domain>`.

| Variable | Value |
| --- | --- |
| `VITE_API_BASE_URL` | Address of the API, without `/api`, e.g. `https://odie-api-123456789.europe-west1.run.app` |
| `VITE_OIDC_ISSUER` | Exactly the `OIDC_ISSUER` of the API. Auth0's ends with a slash |
| `VITE_OIDC_CLIENT_ID` | The client ID of the web app, the `OIDC_CLIENT_ID` of the API |
| `VITE_OIDC_REDIRECT_URI` | `https://<your-domain>/callback` |
| `VITE_OIDC_POST_LOGOUT_REDIRECT_URI` | `https://<your-domain>/` |
| `VITE_OIDC_SCOPE` | `openid profile email`, for Auth0 `openid profile email offline_access` |
| `VITE_OIDC_AUDIENCE` | Auth0 only: the `OIDC_AUDIENCE` of the API, e.g. `https://odie-api` |

They become part of the files that every visitor downloads, so never put a secret there. A change only takes effect with a new deployment.

Then tell the other two services about the new address:

- **API:** allow it to call the API.

  ```bash
  gcloud run services update odie-api --region "$REGION" --update-env-vars FRONTEND_ORIGINS=https://<your-domain>
  ```

  Also change it in `.env.prod`, or the next deployment of the API brings the old value back.
- **Auth0:** in the application's settings, add `https://<your-domain>/callback` to the **Allowed Callback URLs**, and `https://<your-domain>/` to the **Allowed Logout URLs**. Add `https://<your-domain>` to the **Allowed Web Origins**. So that sessions can be renewed, turn on **Allow Refresh Token Rotation** for the application and offline access for the API.
- **Zitadel:** add the same two addresses as redirect URI and post-logout URI.

For a domain of your own, add it in Vercel under **Settings > Domains** and use it in all of these places.

## 4. Verify

1. `https://<your-domain>` shows the sign-in page.
2. **Continue as guest** leads to `/dashboard`. In the browser's network tab, `POST /api/v1/guest-token` succeeds.
3. **How Odie works** opens the explanation, and reloading that page works.
4. **Continue with email** goes to the provider and comes back to `/dashboard`.
5. If the API was asleep, a yellow bar says that it is waking up, and disappears once the API answers.
6. The security headers are there:

   ```bash
   curl -sI https://<your-domain> | grep -i -E 'x-content-type|x-frame|referrer'
   ```

## 5. Preview deployments

Every pull request gets its own address, such as `https://odie-git-<branch>-<account>.vercel.app`.

- **API:** works without further steps, because `CORS_ALLOW_ORIGIN_REGEX` allows addresses on `vercel.app`.
- **Guest mode:** works.
- **Sign-in:** does not work by default, because `VITE_OIDC_REDIRECT_URI` leads to the production site. To test it on a branch, give the variable a value for only that branch in Vercel, and add the address to the provider's list for that time.
- If Vercel asks visitors to log in, that is its **Deployment Protection** in the project's settings.

## 6. Local development with the backend

[Local development](../README.md#local-development) in the README starts everything. For the frontend:

- With an empty `VITE_API_BASE_URL`, the dev server passes `/api` on to `http://localhost:8000`, so CORS plays no part. An older `frontend/.env` with `http://localhost:8000` works too.
- The other values in `.env.example` fit the local Keycloak. Its test account is `testuser` with the password `testuser`.
- Without Keycloak, use guest mode.
- `npm run build && npm run preview` serves the production build. It needs all required variables in `frontend/.env`, also `VITE_API_BASE_URL`, and an API that allows `http://localhost:4173`.

## 7. Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| "Odie could not start. Missing settings …" | Environment variables are missing in Vercel | Add them and deploy again |
| CORS errors in the browser's console | The API does not allow the address | Check `FRONTEND_ORIGINS`: with `https://`, without a slash at the end |
| "Signed out: Your session is no longer valid" right after signing in | The API rejects the token | For Auth0, set `VITE_OIDC_AUDIENCE`. Compare the issuer with that of the API, including the slash |
| "Cannot sign in" | `VITE_OIDC_ISSUER` is wrong, or the provider does not allow the address | Open `<issuer>/.well-known/openid-configuration`. For Auth0, check the Allowed Web Origins |
| The provider shows an error about the callback or redirect | `VITE_OIDC_REDIRECT_URI` is not on its list | Add exactly this address |
| 404 when reloading a page | `vercel.json` was not used | Check that the Root Directory is `frontend` |
| The yellow bar stays | Wrong `VITE_API_BASE_URL`, CORS, or the API is down | Open `<API address>/api/v1/healthz`. If Google's own 404 page answers, see [the API's troubleshooting](deploy.md#11-troubleshooting) |
| "Rate limit" when starting the demo | More than 10 guest sessions in an hour from one address | Wait, or raise `RATE_LIMIT_GUEST_TOKEN_PER_HOUR` |

## 8. Free-tier limits

[Vercel's Hobby plan](https://vercel.com/docs/plans/hobby) includes 100 GB of data transfer per month, HTTPS and preview deployments, which is plenty for a demo. Beyond a limit, Vercel can pause the project instead of charging for it. Check [its terms](https://vercel.com/docs/limits/fair-use-guidelines) before using it for a business.

## 9. Link previews

Each page sets its own title and description with `useDocumentMeta`. A shared report has the match and the verdict in its title. This works for browser tabs, bookmarks and Google, which runs JavaScript.

Most apps that show link previews, such as X, Facebook, WhatsApp and Slack, do not run JavaScript. They only read `index.html`, so every link gets the same general preview, also for shared reports.

To change that later, a Vercel Edge Function could answer `/report/:shareToken`: fetch the report from the API, put its title and description into the HTML, and return that. It needs a rewrite in `vercel.json` before the one for all other paths. Preview images would be made in the same place.

## 10. Phones and accessibility

- **Phones:** below 768 px, the menu opens from a bar at the top. Wide tables scroll sideways inside their card.
- **Keyboard:** the first Tab reaches a link that skips the menu. The focus is always outlined.
- **Screen readers:** charts have a text version, buttons with only an icon have a name, and running analyses announce their progress.
- **Motion:** animations are off if the device asks for reduced motion.

Not tested yet: a real screen reader such as NVDA or VoiceOver.

## 11. Lighthouse

After a deployment, open Chrome's developer tools, choose **Lighthouse > Analyze page load**, and run it for `/login` and for a shared report. Good targets are 85 for performance and 90 for accessibility, best practices and SEO.

If performance is too low, look at the JavaScript first. All pages are in one file, and the build warns that it is larger than 500 kB. Loading the pages separately with `lazy` in `src/routes/index.tsx` would shrink it.
