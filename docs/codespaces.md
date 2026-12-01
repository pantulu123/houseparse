# Using the flat finder in GitHub Codespaces (no terminal needed)

Everything happens in the browser. The app runs in a private cloud machine tied to your GitHub account; the
address it opens on is only reachable when you are signed in to GitHub.

## First time
1. On the repository page on github.com, switch to the branch that has the app, click the green **Code** button,
   open the **Codespaces** tab and click **Create codespace on ...**.
2. Wait a few minutes while it sets itself up (it installs everything and builds the app).
3. A new browser tab opens with the app. If it does not, open the **Ports** tab at the bottom of the
   codespace window and click the globe icon next to **Flat finder (8000)**.
4. In the app: click **Draw area** and click around the area you want on the map (double-click to finish).
5. Click **Settings**: set rent, bedrooms, bathrooms, furnishing, your office postcode and commute limit,
   click **Use the area I drew on the map**, optionally paste a TfL key, then **Save settings**.
6. Click **Update listings**. The first update takes about 30 to 40 minutes (the crawler waits a few seconds
   between requests on purpose). Click the status text next to the button to watch progress.

## After that
- Open the codespace again from github.com (Code > Codespaces); the app opens on its own and your data is kept.
- **Update listings** fetches new and changed listings (allowed twice a day) and recalculates.
- **Recalculate** reuses the listings you have, for example after changing your office or commute limit.
- If Rightmove ever blocks a request, the update stops and says so. It will not try to get around a block.

## Costs and limits
- Personal GitHub accounts get free Codespaces hours each month. Stop the codespace when you are done
  (github.com/codespaces, ... menu, **Stop codespace**); it also stops itself after a period of inactivity.
- A codespace you have not used for 30 days is deleted along with its data (GitHub's default retention).
- Your settings, listings and notes live only inside your codespace. Nothing is pushed back to GitHub.
