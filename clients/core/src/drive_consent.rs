//! Per-run permission to control the pointer and keyboard. Separate from
//! stored recipient consent: neither a previous run nor --yes grants it.

pub fn request(ask: &mut dyn FnMut(&str) -> Option<String>) -> Result<(), String> {
    let answer = ask(
        "Drive mode can move your pointer, click and type into the foreground app. \
         Private mode restricts input to the selected app; otherwise input can reach any app. \
         User input interrupts the agent; press Esc twice to stop. Esc may not reach Freefall \
         while an administrator window has focus; close this terminal to stop instead. \
         Risky actions still require approval and this terminal client denies them. \
         Type DRIVE and Enter to allow control for this run, or anything else to cancel: ",
    );
    match answer.as_deref().map(str::trim) {
        Some("DRIVE") => Ok(()),
        _ => Err("drive cancelled: explicit terminal consent is required for each run".into()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_explicit_drive_accepts() {
        for answer in [
            None,
            Some(""),
            Some("\n"),
            Some("yes"),
            Some("y"),
            Some("drive"),
            Some("n"),
        ] {
            assert!(request(&mut |_| answer.map(String::from)).is_err());
        }
        assert!(request(&mut |_| Some("DRIVE\r\n".into())).is_ok());
    }

    #[test]
    fn permission_is_never_remembered() {
        let mut answers = [Some("DRIVE".into()), None].into_iter();
        let mut asked = 0;
        let mut ask = |_: &str| {
            asked += 1;
            answers.next().unwrap()
        };
        assert!(request(&mut ask).is_ok());
        assert!(request(&mut ask).is_err());
        assert_eq!(asked, 2);
    }

    #[test]
    fn disclosure_explains_control_stop_and_limits() {
        request(&mut |question| {
            for words in ["click and type", "Private mode", "Esc twice", "administrator", "denies"] {
                assert!(question.contains(words));
            }
            Some("DRIVE".into())
        })
        .unwrap();
    }
}
