// Activity reports can only go to ambassadors, so the other names step aside while the box is ticked.
const report = document.getElementById("id_report");
const assignee = document.getElementById("id_assignee");
if (report && assignee) {
  const others = [...assignee.options].filter((option) => option.value && !option.text.endsWith("(Ambassador)"));
  const limit = () => {
    others.forEach((option) => { option.hidden = option.disabled = report.checked; });
    if (report.checked && others.includes(assignee.selectedOptions[0])) assignee.value = "";
  };
  report.addEventListener("change", limit);
  limit();
}
