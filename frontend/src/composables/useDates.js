/* One way to write a date in the workspace: "February 21, 2027", never
   "2027-02-21". Takes a date or a date-time string from the API. */
export const longDate = (iso) => (iso
  ? new Date(`${String(iso).slice(0, 10)}T00:00:00`)
      .toLocaleDateString(undefined, { year: 'numeric', month: 'long', day: 'numeric' })
  : '')

/* The same, with the time: "February 21, 2027 at 9:00 AM". */
export const longDateTime = (iso) => (iso
  ? `${new Date(iso).toLocaleDateString(undefined, { year: 'numeric', month: 'long', day: 'numeric' })
    } at ${new Date(iso).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' })}`
  : '')
