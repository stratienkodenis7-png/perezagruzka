@app.route("/admin/user/<int:uid>/reset_password", methods=["POST"])
@admin_required
def admin_reset_password(uid):
    user = db.session.get(User, uid)
    if not user:
        flash("Пользователь не найден", "error")
        return redirect(request.referrer or url_for("admin_clients"))

    new_password = request.form.get("new_password", "").strip()
    if len(new_password) < 6:
        flash("Пароль минимум 6 символов", "error")
        return redirect(request.referrer or url_for("admin_clients"))

    user.password_hash = generate_password_hash(new_password)
    db.session.commit()
    flash(f"Пароль пользователя {user.username} обновлён", "success")
    return redirect(request.referrer or url_for("admin_clients"))


@app.route("/admin/user/<int:uid>/toggle_block", methods=["POST"])
@admin_required
def admin_toggle_block(uid):
    user = db.session.get(User, uid)
    if not user:
        flash("Пользователь не найден", "error")
        return redirect(request.referrer or url_for("admin_clients"))

    if user.id == current_user.id:
        flash("Нельзя заблокировать самого себя", "error")
        return redirect(request.referrer or url_for("admin_clients"))

    user.is_blocked = not user.is_blocked
    db.session.commit()
    flash(f"Пользователь {user.username} {'заблокирован' if user.is_blocked else 'разблокирован'}", "success")
    return redirect(request.referrer or url_for("admin_clients"))
